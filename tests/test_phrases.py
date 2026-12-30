import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from phrases import MAX, clean, split  # noqa: E402


def flat(text):
    return [p for line in split(text) for p in line["phrases"]]


class Split(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(flat("One. Two? Three!"), ["One.", "Two?", "Three!"])

    def test_not_sentence_ends(self):
        for text in ("Dr. Smith paid 3.50 euros.", "See Fig. 3 for J. Smith.",
                     "Use tools, e.g. Python.", "1. First item"):
            self.assertEqual(flat(text), [text])

    def test_no_as_a_word(self):
        self.assertEqual(flat("I said no. Then I left."), ["I said no.", "Then I left."])

    def test_quotes_stay_with_sentence(self):
        self.assertEqual(flat('He said "go." Then left.'), ['He said "go."', "Then left."])

    def test_hard_wrap_joined_and_paragraphs_kept(self):
        wrapped = "This line is long enough that it was clearly wrapped by\nan editor.\n\nNext."
        lines = split(wrapped)
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[0]["phrases"]), 1)

    def test_lists_kept(self):
        self.assertEqual(flat("Items:\n- one\n- two"), ["Items:", "- one", "- two"])

    def test_long_sentences_shortened_without_losing_text(self):
        for text in ("word " * 300 + "end.", "clause here, " * 60 + "end.", "x" * 1000):
            parts = flat(text)
            self.assertTrue(all(len(p) <= MAX for p in parts))
            self.assertEqual("".join(parts).replace(" ", ""), text.replace(" ", ""))

    def test_clean_markdown(self):
        for markdown, plain in (
                ("## Title\n\n**Bold** and *soft* `code_name`.", "Title\n\nBold and soft code_name."),
                ("See [the docs](https://x.y/z) or https://a.b", "See the docs or (link)"),
                ("a\n```py\nx = 1\n```\nb", "a\n\n(Code not read.)\n\nb"),
                ("| A | B |\n|---|---|\n| 1 | 2 |", "A, B.\n\n1, 2."),
                ("* one\n* two", "- one\n- two"),
                ("2 * 3 * 4 and snake_case_name", "2 * 3 * 4 and snake_case_name")):
            self.assertEqual(clean(markdown), plain)

    def test_empty(self):
        self.assertEqual(split(" \n\n "), [])


if __name__ == "__main__":
    unittest.main()
