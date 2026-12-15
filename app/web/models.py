"""Read-only views of the forwarder's tables. The forwarder owns the schema (`db.py`), so Django never migrates them."""

from django.db import models


class Chat(models.Model):
    id = models.BigIntegerField(primary_key=True)
    title = models.TextField(null=True)
    type = models.CharField(max_length=32, null=True)
    username = models.CharField(max_length=128, null=True)

    class Meta:
        managed = False
        db_table = "chats"

    def __str__(self):
        return self.title or str(self.id)


class Topic(models.Model):
    chat = models.ForeignKey(Chat, models.DO_NOTHING, db_constraint=False)
    telegram_topic_id = models.IntegerField()
    name = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = "topics"

    def __str__(self):
        return self.name or f"Tema {self.telegram_topic_id}"


class TelegramUser(models.Model):
    id = models.BigIntegerField(primary_key=True)
    username = models.CharField(max_length=128, null=True)
    first_name = models.TextField(null=True)
    last_name = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = "telegram_users"

    def __str__(self):
        return self.first_name or self.username or str(self.id)


class Message(models.Model):
    telegram_id = models.BigIntegerField()
    chat = models.ForeignKey(Chat, models.DO_NOTHING, db_constraint=False)
    topic = models.ForeignKey(Topic, models.DO_NOTHING, db_constraint=False, null=True)
    user = models.ForeignKey(TelegramUser, models.DO_NOTHING, db_constraint=False, null=True, related_name="+")
    text = models.TextField(null=True)
    date = models.CharField(max_length=19, help_text="UTC, YYYY-MM-DD HH:MM:SS")
    reply_to_telegram_id = models.BigIntegerField(null=True)
    reply_to_user = models.ForeignKey(TelegramUser, models.DO_NOTHING, db_constraint=False, null=True, related_name="+")
    has_media = models.IntegerField()
    media_type = models.CharField(max_length=32, null=True)

    class Meta:
        managed = False
        db_table = "messages"


class Analysis(models.Model):
    topic = models.ForeignKey(Topic, models.DO_NOTHING, db_constraint=False, null=True)
    analysis_type = models.CharField(max_length=64)
    model = models.CharField(max_length=64)
    input_tokens = models.IntegerField(null=True)
    output_tokens = models.IntegerField(null=True)
    result_json = models.TextField(null=True)
    created_at = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = "analyses"
        verbose_name_plural = "analyses"
