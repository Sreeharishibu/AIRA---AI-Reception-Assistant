# AIRA – AI College Reception Assistant

Ask a question (typed or spoken) and AIRA answers in this order:

1. **MySQL first** – trained Q&A, inventory, placement summary, announcements.
2. **ChromaDB next** – if MySQL has no sufficient data, the question is converted to an embedding and the uploaded PDFs are searched.
   The best passages go to the **Groq LLM**, which writes the answer (RAG).
3. **Not found** – otherwise AIRA shows: *"I'm sorry, I couldn't find sufficient information regarding that…"*

| Data you add in the admin panel | Where it is stored |
|---|---|
| Trained Q&A, inventory, placement summary, announcement/placement images, document records | **MySQL** |
| Text of uploaded PDFs (as searchable chunks) | **ChromaDB** (`chroma_db/` folder) |

## 1. One-time setup (Windows commands; on Mac/Linux use `python3`, `source venv/bin/activate`, `cp`)

```bat
:: 1. MySQL: create the database and user (edit the password inside the file first)
mysql -u root -p < setup_mysql.sql

:: 2. Python environment
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

:: 3. Settings
copy .env.example .env
notepad .env          :: set MYSQL_PASSWORD, GROQ_API_KEY (and GROQ_MODEL if needed)

:: 4. Create tables and load your existing data (48 Q&A, inventory, placements, images, 3 PDFs)
python manage.py migrate
python manage.py loaddata fixtures/aira_initial_data.json

:: 5. Put the PDFs into ChromaDB (needs internet the first time: it downloads the ~80 MB embedding model)
python manage.py reindex_documents

:: 6. Create logins
python manage.py create_aira_user admin --admin      :: admin panel
python manage.py create_aira_user kiosk              :: chat kiosk only

:: 7. Verify everything
python manage.py check_setup --ping-llm
```

`check_setup` prints `[ OK ]` / `[FAIL]` for MySQL, ChromaDB, the embedding model and Groq.

## 2. Run

```bat
venv\Scripts\activate
python manage.py runserver
```

Open <http://127.0.0.1:8000/> and sign in.
* `admin` → admin panel (`/home/`). * `kiosk` → chat screen (`/userhome/`).
* The browser microphone only works on `http://localhost` / `127.0.0.1` or over HTTPS
  (`python manage.py runsslserver 0.0.0.0:8000 --certificate certs/127.0.0.1+1.pem --key certs/127.0.0.1+1-key.pem`).

## 3. Using the admin panel

* **Query Management** – add / edit / delete trained Q&A. In the *query* box put several ways of asking, separated by commas. **Bulk Upload** accepts Excel/CSV (`query, response`).
* **Inventory** – add / edit items; **Bulk Upload** accepts Excel/CSV (`name, category, quantity, location, notes`).
* **Document Knowledge** – upload a PDF. Status shows *Processing → Indexed · N chunks*. A scanned (image-only) PDF shows *No readable text*: OCR it first. The same PDF cannot be uploaded twice. Deleting a document also removes it from ChromaDB.
* **Placement Summary**, **Display Content** (announcement/placement images), **Analytics** (from `aira_query_log.xlsx`).

## 4. Good to know

* **Groq model:** Groq retired `llama-3.1-8b-instant` on 16 Aug 2026, so the default is `openai/gpt-oss-20b`. Change `GROQ_MODEL` in `.env` to use any model your Groq account offers.
  Without a Groq key AIRA still answers from MySQL, and shows the best PDF passage for strong matches.
* **Security:** the old `admin/admin` and `user/user` logins and the API key inside `settings.py` were removed. Keys and passwords now live only in `.env` (never share it). **Revoke the Groq key that was in your old `settings.py`** at <https://console.groq.com/keys> and create a new one.
* **Tuning:** if AIRA ignores relevant PDF passages raise `CHROMA_MAX_DISTANCE` (e.g. 0.9); if it quotes unrelated ones lower it (e.g. 0.65).
* **Tests:** `python manage.py test aira_app` (needs the `test_aira_db` privilege from `setup_mysql.sql`, or run with `AIRA_DB_ENGINE=sqlite3`).
* `backup/` holds your original `db.sqlite3`, query log and test files; nothing in it is used by the app.
