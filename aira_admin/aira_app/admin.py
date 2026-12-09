from django.contrib import admin

from .models import ChatbotQuery, CollegeDocument, DetailImage, InventoryItem, PlacementSummary


@admin.register(ChatbotQuery)
class ChatbotQueryAdmin(admin.ModelAdmin):
    list_display = ("id", "short_query", "short_response")
    search_fields = ("query", "response")

    @admin.display(description="Query")
    def short_query(self, obj):
        return obj.query[:80]

    @admin.display(description="Response")
    def short_response(self, obj):
        return obj.response[:80]


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "quantity", "location", "updated_at")
    list_filter = ("category",)
    search_fields = ("name", "location", "notes")


@admin.register(CollegeDocument)
class CollegeDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "chunk_count", "uploaded_at")
    readonly_fields = ("status", "chunk_count", "status_message", "file_hash", "extracted_text")
    search_fields = ("title",)


admin.site.register(DetailImage)
admin.site.register(PlacementSummary)
