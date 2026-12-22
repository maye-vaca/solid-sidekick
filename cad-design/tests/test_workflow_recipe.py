"""Workflow recipe stays generic and reuses bounded, opt-in foundation contracts."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WorkflowRecipeTests(unittest.TestCase):
    def test_generic_phases_and_existing_gates_remain_explicit(self):
        content = (ROOT / "recipes" / "initial-tracked-model.md").read_text(encoding="utf-8")
        for token in ("approved interpreter", "new_project.py", "status --compact", "doctor --compact",
                      "lookup.py", "design_brief.json", "checks.py", "execution plan",
                      "execution record-read", "operator reports", "incremental qualify",
                      "incremental verify", "Only the user chooses Apply", "no shape, dimensions",
                      "preserve", "not geometry/browser qualification"):
            self.assertIn(token.lower(), content.lower())
        self.assertLessEqual(len(content), 5000)
        self.assertLessEqual(len(content.splitlines()), 120)
        for forbidden in ("drilled", "plate_with_holes", "60", "40", "52", "hole_"):
            self.assertNotIn(forbidden, content)


if __name__ == "__main__":
    unittest.main()
