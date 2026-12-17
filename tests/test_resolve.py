"""Tests for resolve/Heartline.lua, run with LuaJIT through lupa (pip install lupa).

Skipped when lupa isn't installed, so the main tests need nothing extra.
"""
import os
import tempfile
import unittest

try:  # Fusion runs LuaJIT; use it when lupa ships it
    from lupa.luajit21 import LuaRuntime
except ImportError:  # pragma: no cover
    try:
        from lupa import LuaRuntime
    except ImportError:
        LuaRuntime = None

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "resolve", "Heartline.lua")

GPX = """<?xml version="1.0"?>
<gpx xmlns="http://www.topografix.com/GPX/1/1" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1" version="1.1">
<trk><trkseg>
<trkpt lat="50" lon="6"><time>2026-11-07T14:00:00Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>120</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
<trkpt lat="50" lon="6"><time>2026-11-07T14:00:10.0Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:speed>12.5</gpxtpx:speed><gpxtpx:hr>140</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
<trkpt lat="50" lon="6"><time>2026-11-07T14:00:10.5Z</time></trkpt>
<trkpt lat="50" lon="6"><time>2026-11-07T14:01:00Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>150</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
</trkseg></trk></gpx>"""


@unittest.skipIf(LuaRuntime is None, "lupa not installed")
class ResolveScriptTest(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("HEARTLINE_TEST = true; function Text(s) return s end")
        with open(SCRIPT) as f:
            self.hl = self.lua.execute(f.read())
        fd, self.path = tempfile.mkstemp(suffix=".gpx")
        with os.fdopen(fd, "w") as f:
            f.write(GPX)
        self.t0 = self.hl.parse_time("2026-11-07 14:00:00")

    def series(self, seconds=12):
        return self.hl.build_series(self.hl.read_hr(self.path), self.t0, seconds)

    def test_time_parsing(self):
        self.assertEqual(self.t0, 1794060000)
        self.assertEqual(self.hl.parse_time("2026-11-07T15:00:00+01:00"), self.t0)
        self.assertEqual(self.hl.format_utc(self.t0 + 12.5), "2026-11-07 14:00:12.5")
        self.assertIsNone(self.hl.parse_time("yesterday"))

    def test_read_and_interpolate(self):
        s = self.hl.read_hr(self.path)
        self.assertEqual(len(s), 3)
        self.assertEqual(self.hl.hr_at(s, self.t0 + 5), 130)
        self.assertIsNone(self.hl.hr_at(s, self.t0 + 30))  # 50 s gap
        self.assertIsNone(self.hl.hr_at(s, self.t0 - 1))

    def test_series_and_beats(self):
        bpm, beats = self.series()
        self.assertEqual(bpm[1], 120)
        self.assertEqual(bpm[6], 130)
        self.assertEqual(bpm[12], -1)
        self.assertAlmostEqual(beats[2], 2.0)  # 120 bpm for one second
        values = list(beats.values())
        self.assertTrue(all(b >= a for a, b in zip(values, values[1:])))

    def test_expressions_run_like_fusion(self):
        bpm, beats = self.series()
        text = self.lua.eval("function(e) return (loadstring or load)('return ' .. e) end")
        g = self.lua.globals()
        number = text(self.hl.text_expression(bpm, 0, 25))
        pulse = text(self.hl.pulse_expression(beats, 0, 25))
        g.time = 0
        self.assertEqual(number(), "120")
        self.assertAlmostEqual(pulse(), 1.25)  # a beat at the start
        g.time = 125  # 5 s in
        self.assertEqual(number(), "130")
        g.time = 290  # 11.6 s in, no data
        self.assertEqual(number(), "")
        g.time = 100000  # past the end: holds the last value
        number()
        pulse()

    def test_label_follows_digit_count(self):
        bpm = self.lua.table_from([99, 100, -1, 140])
        self.assertEqual(self.hl.digit_string(bpm), "2333")
        g = self.lua.globals()
        self.lua.execute("function Point(x, y) return {x, y} end")
        label = self.lua.eval("function(e) return (loadstring or load)('return ' .. e) end")(
            self.hl.label_expression(bpm, 0, 25, 0.2, 0.7, 0.03, 0.01))
        g.time = 0
        self.assertAlmostEqual(label()[1], 0.2 + 2 * 0.03 + 0.01)
        g.time = 30
        self.assertAlmostEqual(label()[1], 0.2 + 3 * 0.03 + 0.01)
        self.assertAlmostEqual(label()[2], 0.7)


if __name__ == "__main__":
    unittest.main()
