import unittest

from media_analysis import _parse_timecode, _ratio


class MediaAnalysisHelperTests(unittest.TestCase):
    def test_parses_fractional_frame_rates(self):
        self.assertAlmostEqual(_ratio("30000/1001"), 29.97002997, places=5)
        self.assertEqual(_ratio("25/1"), 25.0)

    def test_handles_missing_or_invalid_frame_rates(self):
        self.assertIsNone(_ratio(None))
        self.assertIsNone(_ratio("0/0"))
        self.assertIsNone(_ratio("not-a-rate"))

    def test_parses_only_non_negative_finite_timestamps(self):
        self.assertEqual(_parse_timecode("12.375"), 12.375)
        self.assertIsNone(_parse_timecode("-1"))
        self.assertIsNone(_parse_timecode("nan"))
        self.assertIsNone(_parse_timecode("invalid"))


if __name__ == "__main__":
    unittest.main()
