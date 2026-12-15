from django.contrib import admin

from .models import Analysis, Chat, Message, TelegramUser, Topic


class ReadOnly(admin.ModelAdmin):
    """The forwarder writes these tables; the admin only browses them."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Message)
class MessageAdmin(ReadOnly):
    list_display = ("date", "topic", "user", "text")
    list_filter = ("topic",)
    search_fields = ("text",)
    list_select_related = ("topic", "user")
    ordering = ("-date",)
    show_full_result_count = False  # COUNT(*) over every message is slow


@admin.register(Analysis)
class AnalysisAdmin(ReadOnly):
    list_display = ("created_at", "analysis_type", "topic", "model", "input_tokens", "output_tokens")
    list_filter = ("analysis_type",)
    ordering = ("-id",)


@admin.register(Topic)
class TopicAdmin(ReadOnly):
    list_display = ("telegram_topic_id", "name", "chat")


admin.site.register(Chat, ReadOnly)
admin.site.register(TelegramUser, ReadOnly, search_fields=("username", "first_name"))
