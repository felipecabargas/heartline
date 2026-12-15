import os, sys, tempfile, unittest
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gpx_hr_merge as m

TPX = "{http://www.garmin.com/xmlschemas/TrackPointExtension/v2}"

GPX = """<?xml version="1.0"?>
<gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1"><trk><trkseg>
<trkpt lat="55.0000000" lon="12.0000000"><ele>10</ele><time>2026-10-18T11:00:00Z</time></trkpt>
<trkpt lat="55.0001000" lon="12.0000000"><ele>10</ele><time>2026-10-18T11:00:01Z</time></trkpt>
<trkpt lat="55.0002000" lon="12.0000000"><time>2026-10-18T11:00:02Z</time></trkpt>
<trkpt lat="55.0003000" lon="12.0000000"><time>2026-10-18T11:00:30Z</time></trkpt>
<trkpt lat="55.0004000" lon="12.0000000"><time>2026-10-18T11:01:00Z</time></trkpt>
</trkseg></trk></gpx>"""

# Fitbit-style TCX in local time (+02:00): 13:00:00 local is 11:00:00 UTC.
TCX = """<?xml version="1.0"?>
<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"><Activities><Activity><Lap><Track>
<Trackpoint><Time>2026-10-18T13:00:00.000+02:00</Time><HeartRateBpm><Value>100</Value></HeartRateBpm></Trackpoint>
<Trackpoint><Time>2026-10-18T13:00:02.000+02:00</Time><HeartRateBpm><Value>110</Value></HeartRateBpm></Trackpoint>
<Trackpoint><Time>2026-10-18T13:00:40.000+02:00</Time><HeartRateBpm><Value>150</Value></HeartRateBpm></Trackpoint>
</Track></Lap></Activity></Activities></TrainingCenterDatabase>"""


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.gpx, self.tcx, self.out = (os.path.join(self.d, n) for n in ("a.gpx", "b.tcx", "out.gpx"))
        open(self.gpx, "w").write(GPX)
        open(self.tcx, "w").write(TCX)

    def hr(self):
        root = ET.parse(self.out).getroot()
        res = []
        for p in root.iter("{http://www.topografix.com/GPX/1/1}trkpt"):
            e = p.find(".//" + TPX + "hr")
            res.append(int(e.text) if e is not None else None)
        return res

    def test_timezones_line_up_and_values_interpolate(self):
        m.merge(self.gpx, self.tcx, self.out)
        self.assertEqual(self.hr()[:3], [100, 105, 110])

    def test_long_gaps_and_out_of_range_stay_empty(self):
        m.merge(self.gpx, self.tcx, self.out, max_gap=10)
        hr = self.hr()
        self.assertIsNone(hr[3])  # inside a 38 s gap
        self.assertIsNone(hr[4])  # after the watch stopped

    def test_offset_shifts_heart_rate(self):
        m.merge(self.gpx, self.tcx, self.out, offset=1)
        self.assertEqual(self.hr()[0], None)  # heart rate now starts at 11:00:01
        self.assertEqual(self.hr()[1], 100)

    def test_speed_and_elevation_are_kept(self):
        s = m.merge(self.gpx, self.tcx, self.out)
        root = ET.parse(self.out).getroot()
        self.assertIn("<ele>10</ele>", open(self.out).read())
        self.assertGreater(s["top_speed_kmh"], 30)  # 11 m per second

    def test_timestamps_with_many_decimals(self):
        self.assertAlmostEqual(m.parse_time("2026-10-18T11:00:00.123456789Z") % 1, 0.123456789, places=6)


if __name__ == "__main__":
    unittest.main()
