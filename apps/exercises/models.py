"""The permanent record of practice. It outlives the labs it happened on.

Only the grader (apps/grading) can mark an attempt passed.
"""
import datetime as dt

from django.conf import settings
from django.db import models
from django.utils import timezone


class Attempt(models.Model):
    class Mode(models.TextChoices):
        GUIDED = "guided", "Guided learning"
        INDEPENDENT = "independent", "Independent challenge"
        FREE = "free", "Free practice"
        EXAM = "exam", "Exam conditions"

    class Status(models.TextChoices):
        STARTED = "started", "Started"
        IN_PROGRESS = "in_progress", "In progress"
        ABANDONED = "abandoned", "Abandoned"
        PASSED = "passed", "Passed"
        NOT_PASSED = "not_passed", "Not passed"
        UNVERIFIED = "unverified", "Completed without verification"
        INFRASTRUCTURE = "infrastructure", "Infrastructure failure"

    OPEN = (Status.STARTED, Status.IN_PROGRESS)

    class Setup(models.TextChoices):
        PENDING = "pending", "Preparing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        SIMULATED = "simulated", "Simulated: nothing was prepared"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts")
    family = models.CharField(max_length=20, blank=True)  # blank for free practice
    level = models.PositiveSmallIntegerField(default=0)
    scenario = models.CharField(max_length=30, blank=True)
    seed = models.BigIntegerField(default=0)
    mode = models.CharField(max_length=12, choices=Mode)
    status = models.CharField(max_length=15, choices=Status, default=Status.STARTED)
    # Snapshot of what was asked, so history stays readable if an exercise is later rewritten.
    title = models.CharField(max_length=160)
    requirements = models.JSONField(default=list)
    difficulty = models.CharField(max_length=20, blank=True)
    skills = models.JSONField(default=list)
    objectives = models.JSONField(default=list)  # examination objective codes
    variation_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    lab = models.ForeignKey("labs.LabEnvironment", on_delete=models.SET_NULL, null=True, blank=True,
                            related_name="attempts")
    environment_type = models.CharField(max_length=12, blank=True)
    distro = models.CharField(max_length=30, blank=True)
    distro_version = models.CharField(max_length=20, blank=True)
    emulated = models.BooleanField(default=False)
    setup_state = models.CharField(max_length=10, choices=Setup, default=Setup.PENDING)
    setup_detail = models.CharField(max_length=300, blank=True)

    reset_count = models.PositiveIntegerField(default=0)
    hint_level = models.PositiveSmallIntegerField(default=0)
    concept_viewed = models.BooleanField(default=False)
    solution_viewed = models.BooleanField(default=False)
    visualizer_viewed = models.BooleanField(default=False)  # a picture of the machine is help too
    prediction = models.TextField(blank=True, max_length=2000)
    active_seconds = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        constraints = [models.UniqueConstraint(
            fields=["user"], condition=models.Q(status__in=["started", "in_progress"]),
            name="one_open_attempt_per_user")]

    @property
    def is_open(self):
        return self.status in self.OPEN

    @property
    def assistance(self):
        """How much help was used. An assisted attempt is never independent evidence."""
        if self.solution_viewed:
            return "solution viewed"
        if self.hint_level >= 3:
            return "substantial help"
        if self.hint_level or self.concept_viewed or self.visualizer_viewed or self.mode == self.Mode.GUIDED:
            return "some help"
        return "no help"


class HintUse(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="hint_uses")
    level = models.PositiveSmallIntegerField()  # 0 means the concept explanation
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["requested_at", "id"]
        constraints = [models.UniqueConstraint(fields=["attempt", "level"], name="one_use_per_level")]


class Reflection(models.Model):
    """An answer in the learner's own words, compared by them with a model answer."""
    class Rating(models.IntegerChoices):
        MISSED = 1, "I missed it"
        PARTLY = 2, "Partly"
        SOLID = 3, "I had it"

    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="reflections")
    key = models.CharField(max_length=20)
    response = models.TextField(max_length=2000)
    self_rating = models.PositiveSmallIntegerField(choices=Rating, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["attempt", "key"], name="one_answer_per_prompt")]


class StudyClock(models.Model):
    """One per learner: how far study time has been credited, so tabs cannot count it twice."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    credited_until = models.DateTimeField()


class StudyInterval(models.Model):
    class Kind(models.TextChoices):
        TERMINAL = "terminal", "Working in the terminal"
        READING = "reading", "Reading the exercise"
        REVIEW = "review", "Reviewing explanations"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    attempt = models.ForeignKey(Attempt, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="intervals")
    kind = models.CharField(max_length=10, choices=Kind)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    seconds = models.PositiveIntegerField()

    class Meta:
        ordering = ["-ended_at"]
        indexes = [models.Index(fields=["user", "ended_at"])]


class RecallLog(models.Model):
    """The learner's own judgement of one recall answer. Practice, not evidence."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=60)
    rating = models.PositiveSmallIntegerField(choices=Reflection.Rating)
    at = models.DateTimeField(default=timezone.now)


class Note(models.Model):
    """The learner's own words about a skill, an exercise, a mistake, a lesson or a command."""
    class Kind(models.TextChoices):
        SKILL = "skill", "Skill"
        EXERCISE = "exercise", "Exercise"
        MISTAKE = "mistake", "Mistake"
        LESSON = "lesson", "Lesson"
        EXPLAIN = "explain", "Lesson, in my own words"
        COMMAND = "command", "Command"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notes")
    kind = models.CharField(max_length=8, choices=Kind)
    key = models.CharField(max_length=80)
    text = models.TextField(max_length=4000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "kind", "key"], name="one_note_per_subject")]


class ExamSession(models.Model):
    """The clock and the learner's marks on the task list. The server's deadline is the only one that counts."""
    attempt = models.OneToOneField(Attempt, on_delete=models.CASCADE, related_name="exam")
    minutes = models.PositiveIntegerField()
    deadline = models.DateTimeField(null=True, blank=True)  # set when the machine is ready
    flags = models.JSONField(default=list)  # task numbers to come back to
    done = models.JSONField(default=list)  # the learner's own ticks; never marks
    confidence = models.JSONField(default=dict)  # {task number: 1..5}, said before the result is known
    expired = models.BooleanField(default=False)

    @classmethod
    def start_clock(cls, attempt):
        for session in cls.objects.filter(attempt=attempt, deadline__isnull=True):
            session.deadline = timezone.now() + dt.timedelta(minutes=session.minutes)
            session.save(update_fields=["deadline"])
            # The machine must outlive the clock.
            lab = attempt.lab
            if lab and lab.expires_at < session.deadline + dt.timedelta(minutes=30):
                lab.expires_at = session.deadline + dt.timedelta(minutes=30)
                lab.save(update_fields=["expires_at"])

    def seconds_left(self):
        if self.deadline is None:
            return self.minutes * 60
        return max(0, int((self.deadline - timezone.now()).total_seconds()))
