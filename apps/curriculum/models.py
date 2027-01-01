"""Versioned curriculum. Imported rows are never edited: a new exam version is a new CurriculumVersion."""
from django.db import models


class CurriculumVersion(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    exam_code = models.CharField(max_length=20)
    rhel_major = models.PositiveSmallIntegerField()
    source_url = models.URLField()
    verified_on = models.DateField()
    persistence_statement = models.TextField()
    content_hash = models.CharField(max_length=64)
    details = models.JSONField(default=dict)  # what the audit recorded: retrieval time, changes, exam facts
    is_active = models.BooleanField(default=False)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["is_active"], condition=models.Q(is_active=True), name="one_active_curriculum")]

    def __str__(self):
        return self.slug


class Category(models.Model):
    version = models.ForeignKey(CurriculumVersion, on_delete=models.PROTECT, related_name="categories")
    code = models.CharField(max_length=8)
    title = models.CharField(max_length=120)
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["version", "code"], name="category_code")]

    def __str__(self):
        return self.title


class ExaminationObjective(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="objectives")
    code = models.CharField(max_length=12)
    text = models.TextField()
    environment = models.CharField(max_length=10, blank=True)  # the lab it needs
    verification = models.TextField(blank=True)  # how the result is checked
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["category__order", "order"]
        constraints = [models.UniqueConstraint(fields=["category", "code"], name="objective_code")]

    def __str__(self):
        return f"{self.code} {self.text}"


class Skill(models.Model):
    class Kind(models.TextChoices):
        OFFICIAL = "official", "Official objective"
        SUPPORTING = "supporting", "Supporting knowledge"
        PROFESSIONAL = "professional", "Beyond the exam"

    version = models.ForeignKey(CurriculumVersion, on_delete=models.PROTECT, related_name="skills")
    slug = models.CharField(max_length=60)
    title = models.CharField(max_length=200)
    evidence = models.JSONField(default=list)
    kind = models.CharField(max_length=12, choices=Kind, default=Kind.OFFICIAL)
    area = models.CharField(max_length=8, blank=True)  # category code, for a skill no objective asks for
    order = models.PositiveSmallIntegerField()
    depth = models.PositiveSmallIntegerField()
    objectives = models.ManyToManyField(ExaminationObjective, related_name="skills")
    prerequisites = models.ManyToManyField(
        "self", through="SkillPrerequisite", symmetrical=False, related_name="dependents")

    class Meta:
        ordering = ["depth", "order"]
        constraints = [models.UniqueConstraint(fields=["version", "slug"], name="skill_slug")]

    def __str__(self):
        return self.slug


class SkillPrerequisite(models.Model):
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="requirement_links")
    requires = models.ForeignKey(Skill, on_delete=models.PROTECT, related_name="dependent_links")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["skill", "requires"], name="one_prerequisite_link"),
            models.CheckConstraint(condition=~models.Q(skill=models.F("requires")), name="no_self_requirement"),
        ]
