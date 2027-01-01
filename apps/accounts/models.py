from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def bounded(low, high):
    return [MinValueValidator(low), MaxValueValidator(high)]


DEFAULT_INTERVALS = "1,3,7,14,30,60"


def parse_intervals(text: str) -> tuple[int, ...]:
    """Days between reviews: rising whole numbers, at least two of them."""
    try:
        values = tuple(int(part) for part in str(text).split(","))
    except ValueError:
        raise ValidationError("Use whole numbers of days separated by commas.") from None
    if not 2 <= len(values) <= 10 or values[0] < 1 or values[-1] > 365 or list(values) != sorted(set(values)):
        raise ValidationError("Give 2 to 10 rising numbers of days between 1 and 365.")
    return values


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
    review_intervals = models.CharField(max_length=60, default=DEFAULT_INTERVALS, validators=[parse_intervals])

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
