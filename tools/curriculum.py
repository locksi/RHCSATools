"""Validate the curriculum data and generate docs/curriculum-coverage.md.

Usage:
    python tools/curriculum.py          # validate and regenerate the matrix
    python tools/curriculum.py --check  # validate; fail if the matrix is stale
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apps.curriculum.data import ROOT, depth_by_skill, load, render, validate  # noqa: E402

MATRIX = ROOT / "docs" / "curriculum-coverage.md"


def main():
    curriculum, skills = load()
    errors = validate(curriculum, skills)
    if errors:
        print("\n".join(errors))
        return 1
    output = render(curriculum, skills)
    if "--check" in sys.argv:
        if not MATRIX.exists() or MATRIX.read_text() != output:
            print("docs/curriculum-coverage.md is stale; run python tools/curriculum.py")
            return 1
    else:
        MATRIX.parent.mkdir(exist_ok=True)
        MATRIX.write_text(output)
    count = sum(len(c["objectives"]) for c in curriculum["categories"])
    print(f"OK: {count} objectives, {len(skills)} skills, max depth {max(depth_by_skill(skills).values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
