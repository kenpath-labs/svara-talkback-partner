"""What is said for text, numbers and symbols."""
import unittest

from svara_reader import text


class Speakable(unittest.TestCase):
    def test_numbers_are_said_the_indian_way(self):
        self.assertEqual(text.speakable("1,50,000"), "one lakh fifty thousand")
        self.assertEqual(text.speakable("3.05"), "three point zero five")

    def test_commas_between_numbers(self):
        self.assertEqual(text.speakable("1,2,3"), "one, two, three")
        self.assertEqual(text.speakable("1,2,300"), "one, two, three hundred")
        self.assertEqual(text.speakable("150,000"), text.speakable("1,50,000"))
        self.assertEqual(text.speakable("29,500.50, paid"), "twenty-nine thousand five hundred point five zero, paid")

    def test_long_numbers_are_read_digit_by_digit(self):
        self.assertEqual(text.speakable("9876543210"), "nine eight seven six five four three two one zero")
        self.assertEqual(text.speakable("007"), "zero zero seven")

    def test_dates_fractions_and_ranges(self):
        for date in ("23/12/2026", "23-12-26", "2026-12-23"):
            with self.subTest(date=date):
                self.assertNotRegex(text.speakable(date), "slash|dash")
        self.assertEqual(text.speakable("1/2"), "one slash two")
        self.assertEqual(text.speakable("10-3"), "ten dash three")

    def test_native_digits(self):
        self.assertEqual(text.speakable("१२"), text.speakable("12"))

    def test_symbols_and_addresses(self):
        self.assertEqual(text.speakable("https://www.example.com"), "example dot com")
        self.assertEqual(text.speakable("50%"), "fifty percent")

    def test_nothing_to_say(self):
        self.assertEqual(text.speakable(""), "")
        self.assertEqual(text.speakable("   \r\n"), "space")
        self.assertEqual(text.speakable("----"), "")

    def test_single_characters(self):
        self.assertEqual([text.character(c) for c in "aZ7."], ["ay", "zed", "seven", "dot"])

    def test_digits_that_are_not_plain_numbers(self):
        for c in "²①":
            with self.subTest(c=c):
                self.assertEqual(text.character(c), c)


class Pieces(unittest.TestCase):
    def test_no_piece_is_too_long_and_nothing_is_lost(self):
        long = "This is a sentence, with a comma. " * 30 + "x" * 500
        pieces = list(text.pieces(long))
        self.assertLessEqual(max(map(len, pieces)), text.LONGEST)
        self.assertEqual("".join("".join(pieces).split()), "".join(long.split()))

    def test_short_sentences_stay_together(self):
        self.assertEqual(list(text.pieces("One. Two.")), ["One. Two."])


class Phrases(unittest.TestCase):
    def join(self, *items):
        return text.phrases(list(items), lambda t, lang: lang)

    def test_name_and_kind_become_one_phrase(self):
        self.assertEqual(self.join({"text": "Autoplay"}, {"text": "button"})[0]["text"], "Autoplay, button")

    def test_position_marks_and_languages_keep_texts_apart(self):
        self.assertEqual(len(self.join({"text": "One"}, {"index": 1}, {"text": "Two"})), 3)
        self.assertEqual(len(self.join({"text": "One", "lang": "en"}, {"text": "दो", "lang": "hi"})), 2)

    def test_the_request_is_not_changed(self):
        first = {"text": "One"}
        self.join(first, {"text": "Two"})
        self.assertEqual(first, {"text": "One"})

    def test_english_gets_a_full_stop_and_hindi_does_not(self):
        self.assertEqual(text.finished("Volume, slider"), "Volume, slider.")
        self.assertEqual(text.finished("नमस्ते"), "नमस्ते")


if __name__ == "__main__":
    unittest.main()
