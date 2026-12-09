"""ChromaDB-backed knowledge store for uploaded PDFs (the RAG half of AIRA)."""
import logging
import os
import re
import threading
import zlib

from django.conf import settings

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_client = None
_collection = None
last_error = ""


# ── Embeddings ───────────────────────────────────────────────────────────────

def _make_hash_embedding_function():
    """Offline bag-of-words embedding. Low quality: for tests/demos only."""
    import numpy as np
    from chromadb import EmbeddingFunction

    class HashEmbeddingFunction(EmbeddingFunction):
        DIM = 384

        def __init__(self):
            pass

        def __call__(self, input):
            out = []
            for text in input:
                vec = np.zeros(self.DIM, dtype=np.float32)
                for tok in re.findall(r"[a-z0-9]+", str(text).lower()):
                    if len(tok) > 3 and tok.endswith("s"):
                        tok = tok[:-1]
                    idx = zlib.crc32(tok.encode()) % self.DIM
                    sign = 1.0 if zlib.crc32((tok + "#").encode()) % 2 else -1.0
                    vec[idx] += sign
                norm = float(np.linalg.norm(vec))
                out.append(vec / norm if norm else vec)
            return out

        @staticmethod
        def name():
            return "aira_hash"

        def get_config(self):
            return {}

        @staticmethod
        def build_from_config(config):
            return HashEmbeddingFunction()

        def default_space(self):
            return "l2"

        def supported_spaces(self):
            return ["l2", "cosine", "ip"]

    return HashEmbeddingFunction()


def _build_embedding_function():
    from chromadb.utils import embedding_functions

    backend = getattr(settings, "EMBEDDING_BACKEND", "default")
    if backend == "hash":
        return _make_hash_embedding_function()
    if backend == "sentence-transformer":
        return embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    return embedding_functions.DefaultEmbeddingFunction()  # MiniLM-L6-v2 via ONNX


def _collection_name():
    backend = getattr(settings, "EMBEDDING_BACKEND", "default")
    return "college_documents" if backend in ("default", "sentence-transformer") else f"college_documents_{backend}"


def reset_vector_store():
    """Forget the cached client (used by tests and after changing settings)."""
    global _client, _collection
    with _lock:
        _client = None
        _collection = None


def get_collection():
    global _client, _collection, last_error
    with _lock:
        if _collection is not None:
            return _collection
        try:
            import chromadb
        except ImportError:
            last_error = "chromadb is not installed (pip install chromadb)"
            logger.error(last_error)
            return None
        try:
            path = str(getattr(settings, "CHROMA_DB_DIR"))
            os.makedirs(path, exist_ok=True)
            _client = chromadb.PersistentClient(path=path)
            _collection = _client.get_or_create_collection(
                name=_collection_name(), embedding_function=_build_embedding_function()
            )
            last_error = ""
            return _collection
        except Exception as exc:
            last_error = f"Could not open ChromaDB: {exc}"
            logger.exception(last_error)
            return None


# ── Chunking & PDF extraction ────────────────────────────────────────────────

def chunk_text(text, chunk_size=800, overlap=150):
    """Split text into ~chunk_size character pieces, breaking on whitespace."""
    text = re.sub(r"[ \t\r\f\v]+", " ", text or "")
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    chunks, i, n = [], 0, len(text)
    while i < n:
        end = min(i + chunk_size, n)
        if end < n:
            cut = max(text.rfind(" ", i + int(chunk_size * 0.6), end), text.rfind("\n", i + int(chunk_size * 0.6), end))
            if cut > i:
                end = cut
        piece = text[i:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        i = max(end - overlap, i + 1)
    return chunks


def extract_pdf_pages(path):
    """Return a list with the text of each PDF page."""
    try:
        from pypdf import PdfReader
    except ImportError:  # older installs
        from PyPDF2 import PdfReader

    reader = PdfReader(path)
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("The PDF is password-protected.")
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    return pages


# ── Write side ───────────────────────────────────────────────────────────────

def add_document_to_vector_db(document_id, title, pages):
    """Replace all chunks of a document. `pages` is a list of page texts (or one string).
    Returns the number of chunks stored; raises if ChromaDB is unavailable."""
    collection = get_collection()
    if collection is None:
        raise RuntimeError(last_error or "ChromaDB is not available")

    page_list = [(0, pages)] if isinstance(pages, str) else list(enumerate(pages, 1))
    ids, docs, metas = [], [], []
    for page_no, page_text in page_list:
        for c_idx, chunk in enumerate(chunk_text(page_text)):
            ids.append(f"{document_id}_p{page_no}_c{c_idx}")
            docs.append(chunk)
            metas.append({"document_id": str(document_id), "title": title, "page": page_no})

    delete_document_from_vector_db(document_id)
    for start in range(0, len(ids), 64):
        collection.upsert(
            ids=ids[start:start + 64],
            documents=docs[start:start + 64],
            metadatas=metas[start:start + 64],
        )
    return len(ids)


def delete_document_from_vector_db(document_id):
    collection = get_collection()
    if collection is None:
        return
    try:
        collection.delete(where={"document_id": str(document_id)})
    except Exception as exc:
        logger.warning("ChromaDB delete error: %s", exc)


def index_document_by_id(document_id):
    """Extract text from the stored PDF, embed it and save it in ChromaDB.
    Updates the document's status so the admin can see what happened."""
    from .models import CollegeDocument as Doc

    doc = Doc.objects.filter(pk=document_id).first()
    if doc is None:
        return f"Document {document_id} no longer exists"

    def finish(status, message="", **extra):
        Doc.objects.filter(pk=document_id).update(status=status, status_message=message[:255], **extra)
        try:
            from .views import _clear_answer_cache

            _clear_answer_cache()
        except Exception:
            pass
        return f"{status}: {message}" if message else status

    Doc.objects.filter(pk=document_id).update(status=Doc.STATUS_PROCESSING, status_message="")
    try:
        if doc.pdf_file and doc.pdf_file.name and os.path.exists(doc.pdf_file.path):
            pages = extract_pdf_pages(doc.pdf_file.path)
        elif doc.extracted_text.strip():
            pages = doc.extracted_text  # imported record without the PDF file
        else:
            return finish(Doc.STATUS_FAILED, "PDF file not found on disk.")
    except Exception as exc:
        return finish(Doc.STATUS_FAILED, f"Could not read the PDF: {exc}")

    text = pages if isinstance(pages, str) else "\n".join(p for p in pages if p.strip())
    if not text.strip():
        delete_document_from_vector_db(document_id)
        return finish(
            Doc.STATUS_NO_TEXT,
            "No selectable text found (scanned/image PDF). Upload a text-based PDF or run OCR first.",
            extracted_text="",
            chunk_count=0,
        )
    try:
        count = add_document_to_vector_db(document_id, doc.title, pages)
    except Exception as exc:
        return finish(Doc.STATUS_FAILED, f"ChromaDB error: {exc}", extracted_text=text, chunk_count=0)
    return finish(Doc.STATUS_INDEXED, "", extracted_text=text, chunk_count=count)


# ── Read side ────────────────────────────────────────────────────────────────

def query_vector_db_with_scores(query_text, n_results=4, max_distance=None):
    """Embed the question, search ChromaDB and return
    [{'document', 'title', 'page', 'distance'}, ...] closer than max_distance."""
    if max_distance is None:
        max_distance = getattr(settings, "CHROMA_MAX_DISTANCE", 0.76)
    collection = get_collection()
    if collection is None:
        return []
    try:
        total = collection.count()
        if total == 0:
            return []
        results = collection.query(
            query_texts=[query_text],
            n_results=min(n_results, total),
            include=["documents", "metadatas", "distances"],
        )
        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        dists = (results.get("distances") or [[]])[0]
        matches = []
        for doc, meta, dist in zip(docs, metas, dists):
            if dist is not None and dist <= max_distance:
                meta = meta or {}
                matches.append({
                    "document": doc,
                    "title": meta.get("title", "College Document"),
                    "page": meta.get("page", 0),
                    "distance": float(dist),
                })
        return matches
    except Exception as exc:
        logger.error("ChromaDB query error: %s", exc)
        return []


def query_vector_db(query_text, n_results=3, max_distance=None):
    return [m["document"] for m in query_vector_db_with_scores(query_text, n_results, max_distance)]


def vector_store_status():
    """Health info for the admin dashboard / `check_setup` command."""
    collection = get_collection()
    if collection is None:
        return {"available": False, "chunks": 0, "error": last_error}
    try:
        return {"available": True, "chunks": collection.count(), "error": ""}
    except Exception as exc:
        return {"available": False, "chunks": 0, "error": str(exc)}
