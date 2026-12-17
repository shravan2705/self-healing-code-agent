import unittest

from duration import parse_duration


class TestParseDuration(unittest.TestCase):
    def test_simple_units(self):
        self.assertEqual(parse_duration("90s"), 90)
        self.assertEqual(parse_duration("5m"), 300)
        self.assertEqual(parse_duration("2h"), 7200)

    def test_combined(self):
        self.assertEqual(parse_duration("1h30m"), 5400)
        self.assertEqual(parse_duration("1h1m1s"), 3661)

    def test_days(self):
        self.assertEqual(parse_duration("2d"), 172800)
        self.assertEqual(parse_duration("1d2h"), 93600)

    def test_spaces(self):
        self.assertEqual(parse_duration("1h 15m"), 4500)
        self.assertEqual(parse_duration(" 45s "), 45)

    def test_decimals(self):
        self.assertEqual(parse_duration("1.5h"), 5400)
        self.assertEqual(parse_duration("0.25m"), 15)

    def test_uppercase(self):
        self.assertEqual(parse_duration("2H30M"), 9000)

    def test_rejects_garbage(self):
        for bad in ["", "abc", "10x", "10 minutes", "h1"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_duration(bad)


if __name__ == "__main__":
    unittest.main()
