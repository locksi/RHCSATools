"""Submissions, the evidence they give, mistakes and reviews. History is never rewritten."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.exercises.models import Attempt


class Submission(models.Model):
    class Kind(models.TextChoices):
        CHECK = "check", "Current-state check"
        FINAL = "final", "Submission for grading"

    class Status(models.TextChoices):
        QUEUED = "queued", "Waiting"
        RUNNING = "running", "Grading"
        GRADED = "graded", "Graded"
        INCOMPLETE = "incomplete", "Could not be fully graded"
        CANCELLED = "cancelled", "Cancelled"
        SUPERSEDED = "superseded", "Discarded: the machine changed"

    ACTIVE = (Status.QUEUED, Status.RUNNING)

    class Persistence(models.TextChoices):
        NOT_REQUIRED = "not_required", "No reboot needed"
        NOT_RUN = "not_run", "Not checked (no reboot)"
        PERSISTED = "persisted", "Survived the reboot"
        TEMPORARY = "temporary", "Temporary configuration"
        BOOT_FAILED = "boot_failed", "The machine did not boot (emergency mode)"
        ERROR = "error", "Could not be checked after the reboot"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="submissions")
    number = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=6, choices=Kind)
    status = models.CharField(max_length=10, choices=Status, default=Status.QUEUED)
    progress = models.CharField(max_length=120, blank=True)
    message = models.CharField(max_length=300, blank=True)

    # The machine this was about. A result for any other machine is discarded.
    lab_id = models.UUIDField()
    machine_id = models.PositiveBigIntegerField()
    generation = models.PositiveIntegerField()

    results = models.JSONField(default=list)  # one entry per requirement
    earned = models.PositiveSmallIntegerField(default=0)
    possible = models.PositiveSmallIntegerField(default=0)
    passed = models.BooleanField(default=False)
    critical = models.BooleanField(default=False)
    persistence = models.CharField(max_length=12, choices=Persistence, default=Persistence.NOT_RUN)
    checkpoint = models.BooleanField(default=False)  # a pre-reboot checkpoint exists

    mode = models.CharField(max_length=12)
    hint_level = models.PositiveSmallIntegerField(default=0)
    assistance = models.CharField(max_length=20)
    explained = models.BooleanField(default=False)  # explanations were asked for
    # 1 (guessing) to 5 (very confident), given before the result was shown. It never earns anything.
    confidence = models.PositiveSmallIntegerField(null=True, blank=True)
    active_seconds = models.PositiveIntegerField(default=0)
    engine_version = models.CharField(max_length=10)
    verification = models.CharField(max_length=40, default="guest-agent")
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["attempt", "number"], name="submission_number"),
            models.UniqueConstraint(fields=["attempt"], condition=models.Q(status__in=["queued", "running"]),
                                    name="one_grading_per_attempt"),
        ]

    @property
    def is_active(self):
        return self.status in self.ACTIVE

    @property
    def percent(self):
        return round(100 * self.earned / self.possible) if self.possible else None

    @property
    def verdict(self):
        if self.status != self.Status.GRADED:
            return self.get_status_display()
        if self.critical:
            return "Not passed: critical failure"
        if self.kind == self.Kind.CHECK:
            return "Current state checked"
        if not self.passed and self.results and not any(r["status"] == "fail" for r in self.results):
            return "Not fully verified"
        return "Passed" if self.passed else "Not passed yet"


class Evidence(models.Model):
    """What one attempt showed about one skill. The first result is kept whatever follows."""
    class Outcome(models.TextChoices):
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="evidence")
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="evidence")
    skill = models.CharField(max_length=60)  # curriculum skill slug
    family = models.CharField(max_length=20)
    level = models.PositiveSmallIntegerField()
    difficulty = models.CharField(max_length=20)
    scenario = models.CharField(max_length=30)  # the problem family for the mastery gates
    seed = models.BigIntegerField()
    objectives = models.JSONField(default=list)
    mode = models.CharField(max_length=12)

    first_outcome = models.CharField(max_length=6, choices=Outcome)
    final_outcome = models.CharField(max_length=6, choices=Outcome, blank=True)
    submission_count = models.PositiveSmallIntegerField(default=1)
    hint_level = models.PositiveSmallIntegerField(default=0)  # highest used
    assistance = models.CharField(max_length=20)  # when the first result was reached
    final_assistance = models.CharField(max_length=20, blank=True)
    independent = models.BooleanField(default=False)
    delayed = models.BooleanField(default=False)  # independent, 7 or more days after the last success
    transfer = models.BooleanField(default=False)  # independent, on a kind of problem not met before
    persistence = models.CharField(max_length=12, blank=True)
    confidence = models.PositiveSmallIntegerField(null=True, blank=True)
    active_seconds = models.PositiveIntegerField(default=0)
    verification = models.CharField(max_length=40)
    engine_version = models.CharField(max_length=10)
    local_date = models.DateField()
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["attempt", "skill"], name="evidence_per_attempt_skill")]


class Mistake(models.Model):
    """One unresolved misunderstanding, however often it is seen."""
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PRACTISING = "practising", "Practising"
        CORRECTED = "corrected", "Corrected"
        VERIFIED = "verified", "Independently verified"
        RECURRING = "recurring", "Recurring"
        RESOLVED = "resolved", "Resolved"

    # Still asking for work. A critical one keeps blocking until it is resolved.
    ACTIVE = (Status.OPEN, Status.PRACTISING, Status.RECURRING)
    UNPROVEN = (*ACTIVE, Status.CORRECTED)

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mistakes")
    key = models.CharField(max_length=80)  # exercise family and concept
    family = models.CharField(max_length=20)
    level = models.PositiveSmallIntegerField()
    concept = models.CharField(max_length=60)
    skills = models.JSONField(default=list)
    area = models.CharField(max_length=80)
    requirement = models.CharField(max_length=300)  # observed: what was not met
    observed = models.CharField(max_length=300)  # observed: what was there instead
    explanation = models.CharField(max_length=400)
    cause = models.TextField(blank=True, max_length=1000)  # the learner's own account
    corrective_action = models.TextField(blank=True, max_length=1000)  # the learner's own account
    advice = models.CharField(max_length=400, blank=True)  # what the evidence supports reviewing
    correction = models.CharField(max_length=300, blank=True)  # what was observed when it was put right
    corrected_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    critical = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN)
    occurrences = models.PositiveSmallIntegerField(default=1)  # attempts it appeared in
    recurrences = models.PositiveSmallIntegerField(default=0)  # times it came back after being resolved
    clean_passes = models.PositiveSmallIntegerField(default=0)
    last_attempt = models.ForeignKey(Attempt, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-last_seen"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="one_mistake_per_concept")]


class ReviewItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    skill = models.CharField(max_length=60)
    step = models.PositiveSmallIntegerField(default=0)
    lapses = models.PositiveSmallIntegerField(default=0)
    due = models.DateField()
    last_reviewed = models.DateField()
    reason = models.CharField(max_length=120)
    confident_miss = models.BooleanField(default=False)  # wrong while confident: look for a misconception

    class Meta:
        ordering = ["due", "skill"]
        constraints = [models.UniqueConstraint(fields=["user", "skill"], name="one_review_per_skill")]


class Observation(models.Model):
    """A read-only look at a lab machine, kept for the visualizers. Never evidence."""
    class Kind(models.TextChoices):
        OBSERVED = "observed", "Observed"
        POST_REBOOT = "post_reboot", "After the grading reboot"

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="observations")
    kind = models.CharField(max_length=12, choices=Kind, default=Kind.OBSERVED)
    generation = models.PositiveIntegerField()  # a reset or restore makes older ones stale
    facts = models.JSONField()
    taken_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-taken_at", "-id"]
