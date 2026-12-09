import hashlib
import logging
import os
import threading

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

logger = logging.getLogger(__name__)


class ChatbotQuery(models.Model):
    """Manually trained Q&A pair. `query` may hold many comma-separated phrasings."""

    query = models.TextField()
    response = models.TextField()

    def __str__(self):
        return self.query[:80]


def detail_image_upload_path(instance, filename):
    """media/announcements/xxx or media/placements/xxx depending on category."""
    if instance.category == "ANNOUNCEMENT":
        folder = "announcements"
    elif instance.category == "PLACEMENT":
        folder = "placements"
    else:
        folder = "others"
    return f"{folder}/{filename}"


class DetailImage(models.Model):
    CATEGORY_CHOICES = [
        ("ANNOUNCEMENT", "Announcement"),
        ("PLACEMENT", "Placement"),
    ]

    title = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    image = models.ImageField(upload_to=detail_image_upload_path)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.category} - {self.title or self.image.name}"


class InventoryItem(models.Model):
    CATEGORY_CHOICES = [
        ("STATIONERY", "Stationery"),
        ("ELECTRONICS", "Electronics"),
        ("LAB", "Lab Equipment"),
        ("FURNITURE", "Furniture"),
        ("OTHER", "Other"),
    ]

    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default="OTHER")
    quantity = models.PositiveIntegerField(default=0)
    location = models.CharField(
        max_length=200, blank=True, help_text="Lab/room/store location (optional)"
    )
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.quantity})"


class PlacementSummary(models.Model):
    total_offers = models.PositiveIntegerField(default=0)
    highest_package = models.CharField(max_length=50)
    average_package = models.CharField(max_length=50)
    top_recruiters = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "Placement Summary"


class CollegeDocument(models.Model):
    """A PDF whose text lives in ChromaDB (this row is only the record/status)."""

    STATUS_PENDING = "pending"
    STATUS_PROCESSING = "processing"
    STATUS_INDEXED = "indexed"
    STATUS_NO_TEXT = "no_text"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_INDEXED, "Indexed"),
        (STATUS_NO_TEXT, "No readable text"),
        (STATUS_FAILED, "Failed"),
    ]

    title = models.CharField(max_length=200)
    pdf_file = models.FileField(upload_to="pdfs/")
    extracted_text = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    chunk_count = models.PositiveIntegerField(default=0)
    status_message = models.CharField(max_length=255, blank=True)
    file_hash = models.CharField(max_length=64, blank=True, db_index=True)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # A freshly uploaded file has not been committed to storage yet.
        is_new_upload = bool(self.pdf_file) and not getattr(self.pdf_file, "_committed", True)
        if is_new_upload:
            self.file_hash = compute_file_hash(self.pdf_file)
            self.status = self.STATUS_PENDING
        super().save(*args, **kwargs)
        if is_new_upload:
            schedule_indexing(self.pk)


def compute_file_hash(field_file):
    digest = hashlib.sha256()
    f = field_file.file
    try:
        f.seek(0)
    except Exception:
        pass
    for chunk in f.chunks() if hasattr(f, "chunks") else iter(lambda: f.read(65536), b""):
        digest.update(chunk)
    try:
        f.seek(0)
    except Exception:
        pass
    return digest.hexdigest()


def schedule_indexing(document_id):
    """Extract the PDF text and store it in ChromaDB (background thread by default)."""
    from .tasks import extract_pdf_text_task

    if getattr(settings, "AIRA_INDEX_IN_BACKGROUND", True):
        def _run():
            from django.db import close_old_connections

            try:
                extract_pdf_text_task(document_id)
            finally:
                close_old_connections()

        threading.Thread(target=_run, daemon=True).start()
    else:
        extract_pdf_text_task(document_id)


@receiver(post_delete, sender=CollegeDocument)
def remove_document_assets(sender, instance, **kwargs):
    """Deleting a document (panel, Django admin or queryset) also removes its
    ChromaDB chunks and the PDF file on disk."""
    try:
        from .vector_store import delete_document_from_vector_db

        delete_document_from_vector_db(instance.pk)
    except Exception as exc:  # never block a delete because of the vector store
        logger.warning("Could not remove chunks for document %s: %s", instance.pk, exc)
    try:
        if instance.pdf_file and instance.pdf_file.name:
            path = instance.pdf_file.path
            still_used = (
                CollegeDocument.objects.filter(pdf_file=instance.pdf_file.name).exists()
            )
            if not still_used and os.path.exists(path):
                os.remove(path)
    except Exception as exc:
        logger.warning("Could not remove PDF file for document %s: %s", instance.pk, exc)
