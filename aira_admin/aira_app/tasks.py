"""Background jobs. Works with or without Celery installed."""
import logging

try:
    from celery import shared_task
except ImportError:  # run the functions directly when Celery is not installed
    def shared_task(func=None, **kwargs):
        if func is None:
            return lambda f: f
        return func

logger = logging.getLogger(__name__)


@shared_task
def extract_pdf_text_task(document_id):
    """Extract a PDF's text, embed it and store the chunks in ChromaDB."""
    from .vector_store import index_document_by_id

    try:
        return index_document_by_id(document_id)
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("Indexing document %s failed", document_id)
        return f"Error indexing document {document_id}: {exc}"
