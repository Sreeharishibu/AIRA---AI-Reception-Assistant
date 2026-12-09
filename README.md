# AIRA – AI College Reception Assistant

**AIRA** is an AI-powered college reception and campus information assistant built with **Django 5.2**, **ChromaDB**, and **Groq LLM**. It provides a touch-friendly **Aira Chat** interface (with voice input, on-screen keyboard, and text-to-speech) alongside an **Admin Console** for managing Q&A pairs, PDF knowledge bases, campus inventory, announcements, placements, and query analytics.

---

## Tech Stack

- **Backend:** Python 3.12+, Django 5.2+
- **Relational Database:** MySQL / MariaDB (`PyMySQL`, `cryptography`) — with SQLite (`AIRA_DB_ENGINE=sqlite3`) local fallback
- **Vector Database & Embeddings:** ChromaDB (`chromadb`) with `all-MiniLM-L6-v2` ONNX embeddings
- **LLM (RAG):** Groq Chat Completions API (default model: `openai/gpt-oss-20b`)
- **PDF Processing:** `pypdf`
- **Data & Logging:** `openpyxl` (Excel/CSV bulk uploads and `aira_query_log.xlsx` analytics)
- **Speech & Audio:** `gTTS` (server-side TTS) + Browser Web Speech API (microphone input)
- **Frontend:** HTML5, CSS3, Vanilla JS, Font Awesome, `simple-keyboard` (on-screen keyboard), Chart.js, SweetAlert2
- **Config & HTTPS (Optional):** `python-dotenv`, `django-sslserver`

---

## Answer Workflow (RAG Pipeline)

When a user asks a question (typed, on-screen keyboard, or spoken), AIRA resolves it in order:

1. **Structured Database First (MySQL / SQLite):** Checks trained Q&A pairs, campus inventory, placement summaries, and announcements.
2. **Vector Search + LLM Next (ChromaDB + Groq):** If no sufficient structured match is found, the question is embedded using `all-MiniLM-L6-v2` and matched against indexed PDF chunks in `chroma_db/` (filtered by `CHROMA_MAX_DISTANCE`). Relevant passages are passed to the Groq LLM to generate a grounded response.
3. **Fallback:** If neither source has enough information, AIRA responds with a polite fallback message and logs the query to `aira_query_log.xlsx` for admin review.

---

## Default Login Credentials

| Role | Username | Password | Landing Page |
|---|---|---|---|
| **Admin Console** | `admin` | `admin123` | `/home/` |
| **Aira Chat** | `user` | `user123` | `/userhome/` |

> **Security Note:** Change these default passwords before deploying to production, and never commit your `.env` file or API keys.

---

## Data Storage Overview

| Data Type | Storage |
|---|---|
| Trained Q&A, inventory items, placement summary, announcement/placement images, document metadata | **MySQL / SQLite** |
| Extracted & chunked text from uploaded PDFs | **ChromaDB** (`chroma_db/`) |
| Query history & analytics | **Excel** (`aira_query_log.xlsx`) |

---

## Setup & Installation

### 1. Environment & Dependencies

```bash
cd aira_admin
python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
# source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure `.env`

Copy `.env.example` to `.env` in `aira_admin/`:

```bash
copy .env.example .env   # Windows
# cp .env.example .env   # Mac/Linux
```

Update `.env` with your settings:
- **Database:** Set `AIRA_DB_ENGINE=mysql` (with `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`) **or** `AIRA_DB_ENGINE=sqlite3` for local SQLite.
- **Groq API:** Set `GROQ_API_KEY=<your-groq-api-key>` (from <https://console.groq.com/keys>) and `GROQ_MODEL=openai/gpt-oss-20b`.
- **Django:** Set a random `DJANGO_SECRET_KEY`.

*(If using MySQL, run `mysql -u root -p < setup_mysql.sql` first.)*

### 3. Initialize Database, Data & Embeddings

```bash
python manage.py migrate
python manage.py loaddata fixtures/aira_initial_data.json
python manage.py reindex_documents
```

> `reindex_documents` downloads the ~80 MB `all-MiniLM-L6-v2` embedding model on the first run (requires internet) and indexes text-based PDFs into `chroma_db/`. Scanned image-only PDFs require OCR before uploading.

### 4. Create Users

```bash
python manage.py create_aira_user admin --admin --password admin123
python manage.py create_aira_user user --password user123
```

### 5. Verify Setup

```bash
python manage.py check_setup --ping-llm
```

---

## Running the Project

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000/> and sign in:
- **`admin`** → Admin Console (`/home/`)
- **`user`** → Aira Chat (`/userhome/`)

> **Microphone Access on LAN:** Browsers allow microphone access only on `http://127.0.0.1` / `localhost` or over HTTPS. For LAN access, run:
> ```bash
> python manage.py runsslserver 0.0.0.0:8000 --certificate certs/127.0.0.1+1.pem --key certs/127.0.0.1+1-key.pem
> ```

---

## Admin Features

- **Query Management:** Add, edit, delete, or bulk-upload (`query, response` Excel/CSV) trained Q&A pairs.
- **Inventory:** Manage campus items and locations, or bulk-upload (`name, category, quantity, location, notes`).
- **Document Knowledge:** Upload PDFs for RAG indexing (`Processing → Indexed · N chunks`). Deleting a document also removes its vectors from ChromaDB.
- **Placement Summary & Display Content:** Update placement statistics and upload announcement/placement gallery images.
- **Analytics:** View query logs and charts powered by `aira_query_log.xlsx` and Chart.js.

---

## Running Tests

```bash
AIRA_DB_ENGINE=sqlite3 python manage.py test aira_app
```
