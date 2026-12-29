import copy
import unittest

from curriculum import load, validate


class CurriculumDataTest(unittest.TestCase):
    def setUp(self):
        self.curriculum, self.skills = load()

    def test_shipped_data_is_valid(self):
        self.assertEqual(validate(self.curriculum, self.skills), [])

    def test_objective_count_matches_verified_page(self):
        self.assertEqual(sum(len(c["objectives"]) for c in self.curriculum["categories"]), 62)

    def broken(self, mutate):
        skills = copy.deepcopy(self.skills)
        mutate({s["id"]: s for s in skills})
        return "\n".join(validate(self.curriculum, skills))

    def test_detects_cycle(self):
        errors = self.broken(lambda s: s["shell.syntax"]["requires"].append("shell.paths"))
        self.assertIn("prerequisite cycle", errors)

    def test_detects_unknown_prerequisite(self):
        errors = self.broken(lambda s: s["shell.paths"]["requires"].append("nope"))
        self.assertIn("unknown prerequisite nope", errors)

    def test_detects_uncovered_objective(self):
        errors = self.broken(lambda s: s["tuned.profiles"].update(objectives=["ET-01"]))
        self.assertIn("objective RS-06 has no skill", errors)


if __name__ == "__main__":
    unittest.main()
