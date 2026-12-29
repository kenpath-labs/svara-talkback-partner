"""The parts of the NVDA add-on that work without NVDA."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "nvda_addon" / "globalPlugins"))
import _howMuch as how  # noqa: E402
from _version import outdated  # noqa: E402


class HowMuch(unittest.TestCase):
    def test_web_addresses_become_the_site_name(self):
        self.assertEqual(how.withoutClutter("See https://www.example.com/a/b?c=1 now"), "See example.com now")

    def test_markup_goes_and_amounts_stay(self):
        self.assertEqual(how.withoutClutter("## Heading"), "Heading")
        self.assertEqual(how.withoutClutter("**Total** due"), "Total due")
        self.assertEqual(how.withoutClutter("- rslt file"), "rslt file")
        self.assertEqual(how.withoutClutter("- ₹500"), "- ₹500")
        self.assertEqual(how.withoutClutter("> 500"), "> 500")
        for amount in ("-   ₹500", ">\t 500", "-  Rs 500", "- ₹  500", "- Rs500", "- INR500", "- rs 500", "> -5", "> -₹5", "- \u00a0₹500", "> −\u202f.5"):
            with self.subTest(amount=amount):
                self.assertEqual(how.withoutClutter(amount), amount)

    def test_a_line_of_only_decoration_is_never_silent(self):
        self.assertEqual(how.withoutClutter("=========="), "separator")

    def test_a_number_hidden_by_a_narrow_column_is_read(self):
        self.assertEqual(how.cellText("####", lambda: "45,000"), "45,000, does not fit in the column")
        self.assertEqual(how.cellText("#DIV/0!", None), "error, division by zero")
        self.assertEqual(how.cellText("12", None), "12")

    def test_live_text(self):
        self.assertTrue(how.liveTextWanted("3 results found", False, "chrome"))
        self.assertFalse(how.liveTextWanted("x" * 200, False, "chrome"))
        self.assertTrue(how.liveTextWanted("x" * 200, True, "chrome"))

    def test_a_page_title_is_said_once(self):
        title = how.PageTitle()
        self.assertFalse(title.repeats("News - Google Chrome", "News", 0.0))
        self.assertTrue(title.repeats("News", "News", 1.0))
        self.assertFalse(title.repeats("News", "News", 60.0))

    def test_only_the_title_itself_counts_as_a_repeat(self):
        for text, repeated in (("Payment document", True), ("Payment - Audio playing - Google Chrome window", True),
                               ("Payment and 2 more pages - Personal - Microsoft Edge", True),
                               ("Payment failed", False), ("Payment - failed", False), ("Payments", False)):
            with self.subTest(text=text):
                title = how.PageTitle()
                title.repeats("Payment", "Payment", 0.0)
                self.assertEqual(title.repeats(text, "Payment", 1.0), repeated)


class Outdated(unittest.TestCase):
    def test_names_what_differs(self):
        with tempfile.TemporaryDirectory() as folder:
            here, there = Path(folder, "here"), Path(folder, "there")
            for place, files in ((here, {"same.py": "1", "old.py": "1"}), (there, {"same.py": "1", "old.py": "2", "new.py": ""})):
                place.mkdir()
                for name, content in files.items():
                    (place / name).write_text(content)
            self.assertEqual(outdated(here, there), ["new.py", "old.py"])
            self.assertEqual(outdated(here, Path(folder, "missing")), [])


if __name__ == "__main__":
    unittest.main()
