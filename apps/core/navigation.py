"""The primary navigation, and what each not-yet-built section will do."""

NAV = [
    # (slug, label, icon, url name)
    ("dashboard", "Dashboard", "layout-dashboard", "analytics:dashboard"),
    ("today", "Today's Session", "play", "analytics:today"),
    ("path", "Learning Path", "route", "curriculum:browser"),
    ("map", "Knowledge Map", "waypoints", "curriculum:map"),
    ("exercises", "Exercises", "target", "exercises:catalogue"),
    ("lab", "Practice Lab", "square-terminal", "labs:home"),
    ("visual", "Visual Explorer", "eye", "core:visual"),
    ("challenges", "Challenges", "puzzle", "core:challenges"),
    ("reviews", "Review Queue", "repeat", "core:reviews"),
    ("mistakes", "Mistake Journal", "notebook-pen", "core:mistakes"),
    ("exams", "Mock Exams", "timer", "core:exams"),
    ("analytics", "Analytics", "chart-line", "core:analytics"),
    ("settings", "Settings", "settings", "accounts:settings"),
]

PLANNED = {
    "visual": ("Visual Explorer", "eye", "Milestone 6",
               "Storage, permissions, systemd, networking, SELinux, boot and filesystem models, "
               "built from the state of your own lab machine."),
    "challenges": ("Challenges", "puzzle", "Milestone 7",
                   "Troubleshooting faults and logic puzzles on real machines."),
    "reviews": ("Review Queue", "repeat", "Milestone 3",
                "Skills due for spaced retrieval, scheduled from your own results."),
    "mistakes": ("Mistake Journal", "notebook-pen", "Milestone 3",
                 "What the grader observed, what you think caused it, and whether it came back."),
    "exams": ("Mock Exams", "timer", "Milestone 5",
              "Timed practical exams with no hints, graded after submission."),
    "analytics": ("Analytics", "chart-line", "Milestone 8",
                  "Independence, retention and mistake trends, with every calculation shown."),
}
