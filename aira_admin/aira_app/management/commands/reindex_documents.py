from django.core.management.base import BaseCommand

from aira_app.models import CollegeDocument
from aira_app.vector_store import index_document_by_id


class Command(BaseCommand):
    help = "Extract text from every uploaded PDF and (re)store it in ChromaDB."

    def add_arguments(self, parser):
        parser.add_argument("--only-pending", action="store_true", help="Skip documents already indexed")

    def handle(self, *args, **opts):
        docs = CollegeDocument.objects.all().order_by("id")
        if opts["only_pending"]:
            docs = docs.exclude(status=CollegeDocument.STATUS_INDEXED)
        if not docs:
            self.stdout.write("Nothing to index.")
            return
        for doc in docs:
            self.stdout.write(f"#{doc.pk} {doc.title} ... ", ending="")
            self.stdout.flush()
            index_document_by_id(doc.pk)
            doc.refresh_from_db()
            self.stdout.write(f"{doc.status} ({doc.chunk_count} chunks) {doc.status_message}".strip())
