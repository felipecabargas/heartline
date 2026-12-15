# heartline

Add heart rate from your watch to the GPS track from your camera, so a video overlay can show speed, position and heart rate from one file.

<p align="center"><img src="docs/demo.gif" width="320" alt="Onboard F4 footage at the Nürburgring with speed, heart rate and a track map overlaid"></p>

<p align="center"><em>The kind of overlay this is for: speed and track map from GPS, heart rate from a Fitbit. F4 at the Nürburgring, October 2026.</em></p>

I built this for karting and track-day videos. My GoPro records GPS. My Fitbit records heart rate. Overlay tools that read one data source at a time make you choose between them. This merges both into a single GPX, with heart rate and speed on every point.

```
python3 heartline.py track.gpx heart.tcx -o merged.gpx
```

```
Wrote merged.gpx
  10486 points, 7788 with heart rate (74%)
  GPS        2026-10-29T10:32:30.200Z to 2026-10-29T10:49:58.700Z
  Heart rate 2026-10-29T10:37:00.000Z to 2026-10-29T11:16:58.000Z, 107 to 163 bpm
  Top speed  176.3 km/h
```

One Python file, standard library only. Python 3.9 or newer.

```
pip install git+https://github.com/felipecabargas/heartline
heartline track.gpx heart.tcx
```

## What you need

- **A GPS track as GPX.** From GoPro footage, [GPMF Studio](https://cabargas.com/gpmf-studio-site/) exports one. Any GPX with timestamps works: a phone app, a bike computer, a watch.
- **Heart rate as TCX.** Fitbit exports activities as TCX. So do Garmin and most other watches.

## How it works

1. Reads every timed point from the GPX and every heart rate reading from the TCX.
2. Lines them up by time. Time zones are handled for you: GoPro GPS is in UTC, Fitbit exports in local time with an offset, and both end up on the same clock.
3. Watches record heart rate every few seconds. Between two readings, the value is interpolated so the overlay changes smoothly instead of jumping.
4. Where there's no heart rate (before the watch started, after it stopped, or in a gap longer than 10 seconds), the point is left without one. Missing data stays missing. Nothing is made up.
5. Adds speed to every point, from the GPS positions over a one-second window to smooth out jitter.
6. Writes a GPX 1.1 file using the Garmin TrackPointExtension (`gpxtpx:hr`, `gpxtpx:speed`), which overlay tools and Strava understand.

## Using the output

The merged file is a normal GPX 1.1 track with heart rate and speed on every point, so anything that reads heart rate from GPX can use it.

- **[OVRLEY](https://github.com/spirokai/OVRLEY)** (free, open source). Import your video, then import the merged GPX as the activity. It replaces the camera's own data, so you get GPS, speed and heart rate from one source. Check the sync on a moment you can see in both (leaving the pits is a good one), add your speed, heart rate and map widgets, and export.
- **[Telemetry Overlay](https://goprotelemetryextractor.com)** (paid). Load the merged GPX as the telemetry file for your clip.
- **Shotcut and Kdenlive.** Their GPS filters read GPX directly. In Shotcut's GPS Text filter, `#hr#` shows the heart rate.
- **Strava, Garmin Connect and other training apps.** Upload the merged GPX like any activity file to get the route and heart rate together.

To put the overlay into DaVinci Resolve, export a transparent overlay from one of these tools and place it on a track above your footage. A native Resolve script is planned.

## Options

| Option | Default | What it does |
|---|---|---|
| `-o`, `--output` | `<gpx name>_hr.gpx` | Where to write the merged file |
| `--name` | `GPS + heart rate` | Track name inside the file |
| `--offset` | `0` | Seconds to shift the heart rate if the two clocks disagree. Positive moves it later. |
| `--max-gap` | `10` | Don't interpolate across gaps in the heart rate longer than this many seconds |
| `--no-speed` | off | Don't add speed to each point |

## Checking the sync

If the clocks were right, you shouldn't need `--offset`. To check, find a moment you can see in both: pulling into the pits, a stop, a sprint. Heart rate drops a little after you slow down and climbs as you go out again. If it's consistently early or late, shift it with `--offset`.

If the output says no points got a heart rate, the files don't overlap in time. Check that they're from the same day, then try `--offset`.

## Tests

```
python3 -m unittest discover -s tests
```

## License

MIT
