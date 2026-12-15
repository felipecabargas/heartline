#!/usr/bin/env python3
"""
heartline: add heart rate from a watch export (TCX) to a GPS track (GPX).

Built for action-camera overlays: take the GPS track from a GoPro, the heart
rate from a Fitbit (or any watch that exports TCX), and write one GPX file that
has position, speed and heart rate on every point. Overlay tools that only read
one data source at a time (OVRLEY, for example) can then show all three.

Standard library only. Python 3.9+.

    python3 heartline.py track.gpx heart.tcx -o merged.gpx
"""
import argparse
import bisect
import datetime as dt
import math
import re
import sys
import xml.etree.ElementTree as ET

__version__ = "1.0.0"

GPX_NS = ("http://www.topografix.com/GPX/1/1", "http://www.topografix.com/GPX/1/0")
TCX_NS = "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
TPX_NS = "http://www.garmin.com/xmlschemas/TrackPointExtension/v2"


def parse_time(text):
    """ISO 8601 timestamp to UNIX seconds. Handles Z, offsets and any number of decimals."""
    s = text.strip().replace("Z", "+00:00")
    m = re.match(r"^(.*?T\d{2}:\d{2}:\d{2})(\.\d+)?(.*)$", s)
    if not m:
        raise ValueError("Unrecognised timestamp: %r" % text)
    base, frac, tz = m.groups()
    t = dt.datetime.fromisoformat(base + (tz or ""))
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.timestamp() + (float(frac) if frac else 0.0)


def read_heart_rate(tcx_path):
    """Return sorted [(time, bpm)] from every TCX trackpoint that has a heart rate."""
    root = ET.parse(tcx_path).getroot()
    t, h = "{%s}" % TCX_NS, "{%s}" % TCX_NS
    out = []
    for tp in root.iter(t + "Trackpoint"):
        time_el, hr_el = tp.find(t + "Time"), tp.find(h + "HeartRateBpm/" + h + "Value")
        if time_el is not None and hr_el is not None:
            out.append((parse_time(time_el.text), int(round(float(hr_el.text)))))
    out.sort()
    return out


def read_track(gpx_path):
    """Return (namespace, [(time, lat, lon, ele or None)]) for every timed GPX trackpoint."""
    root = ET.parse(gpx_path).getroot()
    ns = next((n for n in GPX_NS if root.tag == "{%s}gpx" % n), GPX_NS[0])
    g = "{%s}" % ns
    pts = []
    for e in root.iter(g + "trkpt"):
        time_el = e.find(g + "time")
        if time_el is None:
            continue
        ele_el = e.find(g + "ele")
        pts.append((parse_time(time_el.text), float(e.get("lat")), float(e.get("lon")),
                    ele_el.text.strip() if ele_el is not None and ele_el.text else None))
    pts.sort()
    return ns, pts


def distance(a, b):
    """Great-circle distance in metres between (lat, lon) pairs."""
    r = 6371000.0
    la1, la2 = math.radians(a[0]), math.radians(b[0])
    dla, dlo = la2 - la1, math.radians(b[1] - a[1])
    x = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * r * math.asin(math.sqrt(x))


def make_hr_lookup(hr, offset=0.0, max_gap=10.0):
    """Heart rate at time t, linearly interpolated between readings.
    Returns None outside the recording, or inside a gap longer than max_gap seconds,
    so missing data stays missing instead of being invented."""
    times = [t + offset for t, _ in hr]

    def at(t):
        if not times or t < times[0] or t > times[-1]:
            return None
        j = bisect.bisect_left(times, t)
        if times[j] == t:
            return hr[j][1]
        t0, t1 = times[j - 1], times[j]
        if t1 - t0 > max_gap:
            return None
        h0, h1 = hr[j - 1][1], hr[j][1]
        return int(round(h0 + (h1 - h0) * (t - t0) / (t1 - t0)))
    return at


def speeds(pts, window=1.0):
    """Speed in m/s at each point, over a centred window to smooth GPS jitter."""
    times = [p[0] for p in pts]
    out = []
    for i, p in enumerate(pts):
        a = bisect.bisect_left(times, p[0] - window / 2)
        b = min(bisect.bisect_right(times, p[0] + window / 2) - 1, len(pts) - 1)
        if a == b:  # sparse track (e.g. 1 Hz): use the neighbouring points
            a, b = max(i - 1, 0), min(i + 1, len(pts) - 1)
        dt_ = times[b] - times[a]
        out.append(distance(pts[a][1:3], pts[b][1:3]) / dt_ if dt_ > 0 else 0.0)
    return out


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def merge(gpx_path, tcx_path, out_path, name=None, offset=0.0, max_gap=10.0, with_speed=True):
    _, pts = read_track(gpx_path)
    hr = read_heart_rate(tcx_path)
    if not pts:
        raise SystemExit("No timed trackpoints found in %s" % gpx_path)
    if not hr:
        raise SystemExit("No heart rate found in %s" % tcx_path)
    hr_at = make_hr_lookup(hr, offset, max_gap)
    spd = speeds(pts) if with_speed else None

    title = name or "GPS + heart rate"
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx xmlns="%s" xmlns:gpxtpx="%s" version="1.1" creator="heartline %s">' % (GPX_NS[0], TPX_NS, __version__),
        "<metadata><name>%s</name></metadata>" % esc(title),
        "<trk><name>%s</name><trkseg>" % esc(title),
    ]
    with_hr = 0
    for i, (t, lat, lon, ele) in enumerate(pts):
        h = hr_at(t)
        with_hr += h is not None
        ext = ""
        if spd is not None:
            ext += "<gpxtpx:speed>%.2f</gpxtpx:speed>" % spd[i]
        if h is not None:
            ext += "<gpxtpx:hr>%d</gpxtpx:hr>" % h
        lines.append('<trkpt lat="%.7f" lon="%.7f">%s<time>%s</time>%s</trkpt>' % (
            lat, lon,
            "<ele>%s</ele>" % esc(ele) if ele is not None else "",
            iso(t),
            "<extensions><gpxtpx:TrackPointExtension>%s</gpxtpx:TrackPointExtension></extensions>" % ext if ext else ""))
    lines.append("</trkseg></trk></gpx>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    hrs = [b for _, b in hr]
    return {
        "points": len(pts),
        "points_with_hr": with_hr,
        "gps_start": iso(pts[0][0]), "gps_end": iso(pts[-1][0]),
        "hr_start": iso(hr[0][0] + offset), "hr_end": iso(hr[-1][0] + offset),
        "hr_min": min(hrs), "hr_max": max(hrs),
        "top_speed_kmh": round(max(spd) * 3.6, 1) if spd else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="heartline",
        description="Add heart rate from a TCX file (Fitbit, Garmin, ...) to a GPX track (GoPro, phone, ...).")
    ap.add_argument("gpx", help="GPS track (.gpx), for example exported from GoPro footage")
    ap.add_argument("tcx", help="heart rate export (.tcx), for example from Fitbit")
    ap.add_argument("-o", "--output", help="output .gpx (default: <gpx name>_hr.gpx)")
    ap.add_argument("--name", help="track name written into the file")
    ap.add_argument("--offset", type=float, default=0.0,
                    help="seconds to shift the heart rate by, if the two clocks disagree (default 0)")
    ap.add_argument("--max-gap", type=float, default=10.0,
                    help="don't interpolate heart rate across gaps longer than this, in seconds (default 10)")
    ap.add_argument("--no-speed", action="store_true", help="don't add a speed field to each point")
    ap.add_argument("--version", action="version", version="heartline " + __version__)
    a = ap.parse_args(argv)

    out = a.output or re.sub(r"\.gpx$", "", a.gpx, flags=re.I) + "_hr.gpx"
    s = merge(a.gpx, a.tcx, out, a.name, a.offset, a.max_gap, not a.no_speed)
    print("Wrote %s" % out)
    print("  %d points, %d with heart rate (%.0f%%)" % (s["points"], s["points_with_hr"], 100.0 * s["points_with_hr"] / s["points"]))
    print("  GPS        %s to %s" % (s["gps_start"], s["gps_end"]))
    print("  Heart rate %s to %s, %d to %d bpm" % (s["hr_start"], s["hr_end"], s["hr_min"], s["hr_max"]))
    if s["top_speed_kmh"] is not None:
        print("  Top speed  %.1f km/h" % s["top_speed_kmh"])
    if s["points_with_hr"] == 0:
        print("  Warning: the files don't overlap in time. Check the dates, or use --offset.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
