from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.context_processors import THEMES

from . import forms
from .services import get_profile, weeks_until_exam_hours


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = forms.ThrottledAuthenticationForm
    redirect_authenticated_user = True


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password.html"
    success_url = reverse_lazy("accounts:settings")

    def form_valid(self, form):
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)


SETTINGS_FORMS = {
    "exam": (forms.ExamTargetForm, "Examination target saved."),
    "availability": (forms.AvailabilityForm, "Study availability saved."),
    "preferences": (forms.PreferencesForm, "Application settings saved."),
}


def build_form(name, profile, data=None):
    form_class = SETTINGS_FORMS[name][0]
    if form_class is forms.AvailabilityForm:
        return form_class(data, profile=profile)
    return form_class(data, instance=profile)


@require_http_methods(["GET", "POST"])
def settings_view(request):
    profile = get_profile(request.user)
    bound = {}
    if request.method == "POST":
        name = request.POST.get("form")
        if name in SETTINGS_FORMS:
            form = build_form(name, profile, request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, SETTINGS_FORMS[name][1])
                return redirect("accounts:settings")
            bound[name] = form
            # Validation writes rejected values onto the instance; drop them.
            profile.refresh_from_db()
    context = {f"{name}_form": bound.get(name) or build_form(name, profile) for name in SETTINGS_FORMS}
    context.update(active="settings", study_hours=weeks_until_exam_hours(profile))
    return render(request, "accounts/settings.html", context)


@require_http_methods(["GET", "POST"])
def profile_view(request):
    profile = get_profile(request.user)
    adding = request.method == "POST" and request.POST.get("form") == "qualification"
    profile_form = forms.ProfileForm(None if adding or request.method == "GET" else request.POST,
                                     instance=profile)
    qualification_form = forms.QualificationForm(request.POST if adding else None)
    if request.method == "POST":
        form = qualification_form if adding else profile_form
        if form.is_valid():
            item = form.save(commit=False)
            if adding:
                item.profile = profile
            item.save()
            messages.success(request, "Qualification added." if adding else "Profile saved.")
            return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {
        "active": "settings", "profile_form": profile_form,
        "qualification_form": qualification_form,
        "qualifications": profile.qualifications.all(),
    })


@require_POST
def delete_qualification(request, pk):
    get_object_or_404(get_profile(request.user).qualifications, pk=pk).delete()
    messages.success(request, "Qualification removed.")
    return redirect("accounts:profile")


@require_POST
def set_theme(request):
    theme = request.POST.get("theme")
    response = redirect("accounts:settings")
    if theme in THEMES:
        profile = get_profile(request.user)
        profile.theme = theme
        profile.save(update_fields=["theme"])
        if request.headers.get("X-Requested-With") == "fetch":
            response = HttpResponse(status=204)
        response.set_cookie("theme", theme, max_age=31536000, samesite="Lax")
    return response
