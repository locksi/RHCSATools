from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def bounded(low, high):
    return [MinValueValidator(low), MaxValueValidator(high)]


class LearnerProfile(models.Model):
    class Theme(models.TextChoices):
        DARK = "dark", "Dark"
        LIGHT = "light", "Light"
        SYSTEM = "system", "Match system"

    class Experience(models.TextChoices):
        NEW = "new", "New to Linux"
        SOME = "some", "Some Linux experience"
        PRACTICAL = "practical", "Practical Linux and infrastructure experience"
        ADVANCED = "advanced", "Daily RHEL administration"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=80, blank=True)
    job_title = models.CharField(max_length=120, blank=True)
    experience = models.CharField(max_length=12, choices=Experience, default=Experience.PRACTICAL)
    theme = models.CharField(max_length=8, choices=Theme, default=Theme.DARK)

    exam_target_date = models.DateField(null=True, blank=True)
    exam_date_provisional = models.BooleanField(default=True)

    weekly_target_hours = models.PositiveSmallIntegerField(default=24, validators=bounded(1, 80))
    default_session_minutes = models.PositiveSmallIntegerField(default=60, validators=bounded(15, 480))
    max_session_minutes = models.PositiveSmallIntegerField(default=120, validators=bounded(15, 480))
    focus_block_minutes = models.PositiveSmallIntegerField(default=25, validators=bounded(10, 90))
    break_minutes = models.PositiveSmallIntegerField(default=5, validators=bounded(1, 30))
    max_review_share = models.PositiveSmallIntegerField(default=35, validators=bounded(10, 80))

    def __str__(self):
        return self.display_name or self.user.get_username()


class StudyAvailability(models.Model):
    profile = models.ForeignKey(LearnerProfile, on_delete=models.CASCADE, related_name="availability")
    weekday = models.PositiveSmallIntegerField(validators=bounded(0, 6))
    minutes = models.PositiveSmallIntegerField(default=0, validators=bounded(0, 720))

    class Meta:
        ordering = ["weekday"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "weekday"], name="one_row_per_weekday"),
            models.CheckConstraint(condition=models.Q(weekday__lte=6), name="weekday_0_to_6"),
        ]


class Qualification(models.Model):
    profile = models.ForeignKey(LearnerProfile, on_delete=models.CASCADE, related_name="qualifications")
    title = models.CharField(max_length=160)
    institution = models.CharField(max_length=160, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True, validators=bounded(1970, 2100))

    class Meta:
        ordering = ["-year", "title"]

    def __str__(self):
        return self.title
