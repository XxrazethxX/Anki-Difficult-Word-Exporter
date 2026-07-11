from __future__ import annotations

import unittest

from difficult_word_exporter.text_cleaning import clean_field


class TextCleaningTests(unittest.TestCase):
    def test_html_cleaning(self) -> None:
        text = "<div>\u0635\u06cc\u0627\u0646\u062a&nbsp;\u06a9\u0631\u062f\u0646</div><br>[sound:test.mp3]"
        self.assertEqual(clean_field(text), "\u0635\u06cc\u0627\u0646\u062a \u06a9\u0631\u062f\u0646")

    def test_persian_preservation(self) -> None:
        text = "\u0645\u06cc\u200c\u0631\u0648\u0645 \u064a \u0643"
        self.assertEqual(clean_field(text), text)

    def test_image_only_markup_is_removed(self) -> None:
        self.assertEqual(clean_field('<img src="x.png">'), "")


if __name__ == "__main__":
    unittest.main()

