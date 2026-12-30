"""Run with python -m unittest test_school_excel in backend.

Set SCHOOL_EXCEL_DIR to the private folder containing the original xlsx files
to enable the optional, read-only snapshot tests. No fixture contains names.
"""

import json
import os
import unittest

import school_excel as ex


def fixture(code, cells, hidden=(), merged=()):
    return ex.Sheet(code, "", cells, list(hidden), list(merged), 0, 20, True)


class ParseTests(unittest.TestCase):
    def test_clocks(self):
        self.assertEqual(ex._slot(" 8：00-9:05 "), ("08:00", "09:05"))
        for value in ["9:00-08:00", "09:60-10:20", "20:00-25:00", "15.05-16:00", ""]:
            self.assertIsNone(ex._slot(value))

    def test_no_personal_cell_text_leakage(self):
        sheet = fixture("B38", {"B2": "周一", "B7": "14:00-16:00", "B8": "姓名勿傳出 语文一对三"})
        items = list(ex._reference(sheet))
        self.assertEqual(items[0]["subject"], "語文")
        self.assertNotIn("勿傳出", json.dumps(items, ensure_ascii=False))

    def test_ignore_hidden_class_and_nonmatching_year(self):
        sheet = fixture("B11", {
            "A1": "2026初三年级春季课程表", "C2": "时间", "D2": "周六",
            "B3": "A班", "C3": "08:00-10:00", "D3": "数学", "C4": "10:00-11:00", "D4": "英语"
        }, hidden=[4], merged=["B3:B4"])
        notes = []
        lessons = list(ex._regular(sheet, [], [], notes))
        self.assertEqual([l["source"] for l in lessons], ["B11!D3"])
        sheet.cells["A1"] = "2025初三年级春季课程表"
        self.assertEqual(list(ex._regular(sheet, [], [], notes)), [])
        self.assertEqual(notes[0]["source"], "B11!A1")


@unittest.skipUnless(os.environ.get("SCHOOL_EXCEL_DIR"), "需要三份原檔的本機路徑")
class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = ex.parse(os.environ["SCHOOL_EXCEL_DIR"])

    def test_sheet_inventory(self):
        s = self.snapshot["sheets"]
        self.assertEqual((len(s), sum(i["merges"] for i in s), sum(i["formulas"] for i in s),
                          sum(len(i["hidden"]) for i in s)), (52, 757, 16, 25))
        self.assertEqual((len(self.snapshot["teachers"]), len(self.snapshot["rooms"])), (14, 6))
        self.assertEqual(self.snapshot["rests"], [])

    def test_base_and_personal_exceptions(self):
        lessons = [l for l in self.snapshot["lessons"] if l["source"].startswith("A02!")]
        self.assertEqual(len(lessons), 82)
        self.assertEqual({l["day"] for l in lessons if l["start"] == "22:00"}, set(range(1, 6)))
        changes = self.snapshot["changes"]
        self.assertEqual(len(changes), 8)
        self.assertEqual({c["day"] for c in changes}, {2, 4})
        for change in changes:
            original = next(x for x in lessons if x["day"] == change["day"] and x["start"] == change["start"])
            self.assertEqual({original["subject"], change["subject"]}, {"英語", "語文"})

    def test_weekend_conflicts_and_source_boundaries(self):
        items = self.snapshot["lessons"]
        by_cell = {l["source"]: l for l in items}
        self.assertEqual(len(by_cell), len(items))
        self.assertNotIn("B11!F16", by_cell)
        self.assertEqual(by_cell["B11!D6"]["end"], "18:10")
        self.assertEqual(by_cell["B11!D7"]["start"], "18:00")
        self.assertIn("B11!D6:D7", [i["source"] for i in self.snapshot["issues"]])
        self.assertTrue(all(l["source"][:3] == "A02" or l["source"][:3] in
                            {f"B{i:02}" for i in ex.GRADES} for l in items))
        self.assertTrue(all(x["source"].startswith("B") for x in self.snapshot["details"]))


if __name__ == "__main__":
    unittest.main()
