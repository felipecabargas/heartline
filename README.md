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

For DaVinci Resolve, use the script below.

## DaVinci Resolve (experimental)

> **Experimental.** Tested in DaVinci Resolve 21 (free) on macOS with one composition. Not yet tried on Windows or Linux, or on long clips. Node names, inputs and the dialog may change. Please [open an issue](https://github.com/felipecabargas/heartline/issues) if it breaks for you.

`resolve/Heartline.lua` builds the overlay inside Resolve itself, as normal Fusion nodes: a BPM number, a small `BPM` label and a heart that beats at your real heart rate. It works in the free version, and since it's Lua, which Resolve has built in, there's nothing else to install.

**Install.** Copy `Heartline.lua` into Resolve's comp scripts folder, then restart Resolve:

- macOS: `~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Comp/`
- Windows: `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Comp\`
- Linux: `~/.local/share/DaVinciResolve/Fusion/Scripts/Comp/`

**Run.** Open your clip on the Fusion page and pick Workspace > Scripts > Comp > Heartline. Then fill in the dialog:

| Field | What to put |
|---|---|
| Heartline GPX | The merged file from `heartline` |
| Sync frame | A frame in the clip where you know the time. The first frame is fine. |
| UTC time at that frame | Its time in UTC, like `2026-10-29 10:45:00.0`. Leave it blank to start at the first heart-rate sample. With a GoPro, the GPS time in the merged file is the clock to trust. |
| Font, Font style | Any font on your computer. Defaults to Helvetica Neue Bold on a Mac and Arial Bold on Windows. |

It adds the `Heartline_*` nodes in front of MediaOut and prints how many seconds got a heart rate. The layout matches the overlay in the GIF above: a red heart, then the number, then a smaller `BPM` on the same line, which follows the number whether it has two or three digits. It starts top left. To move or scale the whole thing, use the `Heartline_Position` node. Restyle colours and sizes however you like. Running the script again (new file, new sync) only swaps the data, so your styling stays. The heart rate lives in expressions rather than keyframes, which keeps long clips fast.

It works on one Fusion composition at a time. Speed and a track map are next.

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

The Resolve script's tests run its Lua with LuaJIT, the same engine Fusion uses. They need `pip install lupa` and are skipped without it.

## License

MIT
