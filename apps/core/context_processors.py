from django.conf import settings

from .navigation import NAV

THEMES = ("dark", "light", "system")


def shell(request):
    theme = request.COOKIES.get("theme")
    profile = getattr(request.user, "profile", None) if request.user.is_authenticated else None
    if profile:
        theme = profile.theme
    return {
        "nav_items": NAV,
        "theme": theme if theme in THEMES else "dark",
        "rhcsa_env": settings.RHCSA_ENV,
        "show_roadmap": settings.RHCSA_SHOW_ROADMAP,
        "labs_simulated": settings.RHCSA_PROVIDER == "development",
    }
