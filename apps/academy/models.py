from django.conf import settings
from django.db import models
from django.utils import timezone


class LessonProgress(models.Model):
    """What a learner did with one lesson. Reading is not evidence: nothing here moves a skill."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lessons")
    lesson = models.CharField(max_length=40)
    opened_at = models.DateTimeField(default=timezone.now)
    last_opened_at = models.DateTimeField(default=timezone.now)
    position = models.CharField(max_length=12, blank=True)  # the part of the page last read
    completed_at = models.DateTimeField(null=True, blank=True)
    bookmarked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-last_opened_at"]
        constraints = [models.UniqueConstraint(fields=["user", "lesson"], name="one_progress_per_lesson")]


class CommandMark(models.Model):
    """A bookmarked command."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="commands")
    command = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["command"]
        constraints = [models.UniqueConstraint(fields=["user", "command"], name="one_mark_per_command")]


class DrillAnswer(models.Model):
    """An answer to a command drill, compared by the application. Practice, never evidence."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="drills")
    drill = models.CharField(max_length=60)
    kind = models.CharField(max_length=10)
    correct = models.BooleanField()
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["user", "drill"])]
