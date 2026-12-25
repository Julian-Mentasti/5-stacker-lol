from __future__ import annotations

import os
import unittest
from typing import get_type_hints

import schedule_checker


class TestSecurityAndHardening(unittest.TestCase):
    def test_web_dashboard_escapes_single_quotes_and_onclick_attrs(self):
        with open(os.path.join("web", "js", "utils.js"), "r", encoding="utf-8") as f:
            utils_js = f.read()
        self.assertIn("&#39;", utils_js)
        self.assertIn("export function escapeJsAttr", utils_js)

        for rel_path in (
            os.path.join("web", "js", "views.js"),
            os.path.join("web", "js", "squad-builder.js"),
        ):
            with open(rel_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn("onclick=\"openPlayerModal('${escapeHtml(", content)
            self.assertNotIn("onclick=\"toggleBuilderPlayer('${escapeHtml(", content)

        with open(os.path.join("web", "js", "app.js"), "r", encoding="utf-8") as f:
            app_js = f.read()
        self.assertIn("escapeHtml(err.message)", app_js)

    def test_schedule_checker_type_hints_resolve_cleanly(self):
        hints = get_type_hints(schedule_checker._format_days_label)
        self.assertIn("days", hints)


if __name__ == "__main__":
    unittest.main()
