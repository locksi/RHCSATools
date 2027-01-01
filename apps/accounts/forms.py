from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.db import transaction
from django.utils import timezone

from .models import (
    WEEKDAYS,
    LearnerProfile,
    Qualification,
    StudyAvailability,
    parse_intervals,
)
from .services import minutes_by_weekday
from .throttle import LoginThrottle


class ThrottledAuthenticationForm(AuthenticationForm):
    def clean(self):
        throttle = LoginThrottle(self.request, self.cleaned_data.get("username", ""))
        if throttle.locked():
            raise forms.ValidationError("Too many failed attempts. Wait five minutes and try again.")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            throttle.record_failure()
            raise
        throttle.reset()
        return cleaned


class ProfileForm(forms.ModelForm):
    class Meta:
        model = LearnerProfile
        fields = ["display_name", "job_title", "experience"]


class QualificationForm(forms.ModelForm):
    class Meta:
        model = Qualification
        fields = ["title", "institution", "year"]


class ExamTargetForm(forms.ModelForm):
    class Meta:
        model = LearnerProfile
        fields = ["exam_target_date", "exam_date_provisional"]
        labels = {"exam_target_date": "Target exam date",
                  "exam_date_provisional": "This date is provisional"}
        widgets = {"exam_target_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def clean_exam_target_date(self):
        value = self.cleaned_data["exam_target_date"]
        if value and value != self.instance.exam_target_date and value < timezone.localdate():
            raise forms.ValidationError("Choose today or a later date.")
        return value


class PreferencesForm(forms.ModelForm):
    class Meta:
        model = LearnerProfile
        fields = ["theme", "default_session_minutes", "max_session_minutes",
                  "focus_block_minutes", "break_minutes", "max_review_share", "review_intervals"]
        labels = {"max_review_share": "Maximum share of a session spent on reviews (%)",
                  "review_intervals": "Review intervals in days (rising, comma separated)",
                  "default_session_minutes": "Default session (minutes)",
                  "max_session_minutes": "Maximum session (minutes)",
                  "focus_block_minutes": "Focus block (minutes)",
                  "break_minutes": "Break (minutes)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["review_intervals"].required = False

    def clean_review_intervals(self):
        text = self.cleaned_data["review_intervals"].replace(" ", "") or self.instance.review_intervals
        parse_intervals(text)
        return text

    def clean(self):
        data = super().clean()
        default, maximum = data.get("default_session_minutes"), data.get("max_session_minutes")
        if default and maximum and default > maximum:
            self.add_error("default_session_minutes", "Cannot exceed the maximum session length.")
        return data


class AvailabilityForm(forms.Form):
    weekly_target_hours = forms.IntegerField(min_value=1, max_value=80, label="Weekly target (hours)")

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        self.fields["weekly_target_hours"].initial = profile.weekly_target_hours
        for day, (name, minutes) in enumerate(zip(WEEKDAYS, minutes_by_weekday(profile), strict=True)):
            self.fields[f"day_{day}"] = forms.IntegerField(
                min_value=0, max_value=720, initial=minutes, label=f"{name} (minutes)")

    def day_fields(self):
        return [self[f"day_{day}"] for day in range(len(WEEKDAYS))]

    @transaction.atomic
    def save(self):
        self.profile.weekly_target_hours = self.cleaned_data["weekly_target_hours"]
        self.profile.save(update_fields=["weekly_target_hours"])
        for day in range(len(WEEKDAYS)):
            StudyAvailability.objects.update_or_create(
                profile=self.profile, weekday=day,
                defaults={"minutes": self.cleaned_data[f"day_{day}"]})
