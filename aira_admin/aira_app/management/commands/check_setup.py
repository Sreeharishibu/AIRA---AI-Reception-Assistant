"""python manage.py check_setup [--ping-llm]  -> verifies MySQL, ChromaDB, embeddings and Groq."""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Check the database, ChromaDB and Groq configuration."

    def add_arguments(self, parser):
        parser.add_argument("--ping-llm", action="store_true", help="Send one real request to Groq")

    def ok(self, msg):
        self.stdout.write(self.style.SUCCESS(f"[ OK ] {msg}"))

    def bad(self, msg):
        self.stdout.write(self.style.ERROR(f"[FAIL] {msg}"))

    def handle(self, *args, **opts):
        from aira_app.models import ChatbotQuery, CollegeDocument, InventoryItem

        try:
            connection.ensure_connection()
            engine = connection.vendor
            self.ok(f"Database connected ({engine}, name={connection.settings_dict['NAME']})")
            self.ok(
                f"Rows: {ChatbotQuery.objects.count()} trained Q&A, {InventoryItem.objects.count()} inventory items, "
                f"{CollegeDocument.objects.count()} documents"
            )
            if engine != "mysql":
                self.stdout.write(self.style.WARNING("[WARN] Not using MySQL. Set AIRA_DB_ENGINE=mysql in .env"))
        except Exception as exc:
            self.bad(f"Database: {exc}")

        from aira_app import vector_store

        status = vector_store.vector_store_status()
        if status["available"]:
            self.ok(f"ChromaDB ready at {settings.CHROMA_DB_DIR} ({status['chunks']} chunks)")
            try:
                coll = vector_store.get_collection()
                coll._embedding_function(["embedding test"])
                self.ok(f"Embedding model works (backend={settings.EMBEDDING_BACKEND})")
            except Exception as exc:
                self.bad(f"Embedding model could not load (needs internet on first run): {exc}")
        else:
            self.bad(f"ChromaDB: {status['error']}")

        if not settings.GROQ_API_KEY:
            self.bad("GROQ_API_KEY is empty. Add it to .env (https://console.groq.com/keys)")
        else:
            self.ok(f"GROQ_API_KEY is set, model = {settings.GROQ_MODEL}")
            if opts["ping_llm"]:
                from aira_app.views import _call_groq_llama

                reply = _call_groq_llama("Reply with the single word: pong", "ping", 20)
                (self.ok if reply else self.bad)(f"Groq replied: {reply!r}" if reply else
                    "Groq did not answer. Check the key, internet access and GROQ_MODEL (see server log).")
