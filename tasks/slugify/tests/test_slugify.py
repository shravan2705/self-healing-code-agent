import unittest

from slugify import slugify


class TestSlugify(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")
        self.assertEqual(slugify("Kubernetes 1.31 is out"), "kubernetes-1-31-is-out")

    def test_no_extra_hyphens(self):
        self.assertEqual(slugify("  --Rust  &  Go--  "), "rust-go")

    def test_accents(self):
        self.assertEqual(slugify("Café Crème"), "cafe-creme")
        self.assertEqual(slugify("Ångström Über Straße"), "angstrom-uber-strae")

    def test_max_length_cuts_at_word_boundary(self):
        s = slugify("The quick brown fox jumps over the lazy dog again and again", max_length=28)
        self.assertEqual(s, "the-quick-brown-fox-jumps")      # a plain slice would give "...-jumps-ov"
        self.assertLessEqual(len(slugify("word " * 40)), 50)

    def test_single_long_word_is_cut(self):
        self.assertEqual(slugify("a" * 80, max_length=10), "a" * 10)

    def test_empty(self):
        self.assertEqual(slugify("!!!"), "untitled")
        self.assertEqual(slugify(""), "untitled")


if __name__ == "__main__":
    unittest.main()
