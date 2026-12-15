--[[
Heartline for DaVinci Resolve (EXPERIMENTAL)

Tested in Resolve 21 (free) on macOS. Node names, inputs and the dialog may
change between versions. Report problems at
https://github.com/felipecabargas/heartline/issues

A Fusion comp script that reads a heartline GPX (a GPS track with heart rate)
and builds a live heart-rate overlay in the open composition: a BPM number,
a small "BPM" label and a heart that beats at the real heart rate.

Works in the free version of Resolve. Written in Lua, which Resolve has built
in, so there is nothing else to install.

Install: copy this file to Resolve's Fusion Scripts/Comp folder
  macOS:   ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Comp/
  Windows: %APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Comp\
  Linux:   ~/.local/share/DaVinciResolve/Fusion/Scripts/Comp/
Run: open the clip on the Fusion page, then Workspace > Scripts > Comp > Heartline.

Everything it builds is a normal Fusion node named Heartline_*. The data lives
in expressions, so running the script again (new file, new sync) only replaces
the data and never touches your fonts, colours, sizes or positions.

https://github.com/felipecabargas/heartline  (MIT)
]]

local VERSION = "0.1.0-experimental"
local PREFIX = "Heartline_"
local MAX_GAP = 10       -- seconds without a sample before the number goes blank
local YELLOW = {243 / 255, 1.0, 82 / 255}   -- #F3FF52
local WHITE = {1.0, 1.0, 1.0}
local RED = {230 / 255, 40 / 255, 50 / 255}

-- ---------------------------------------------------------------------------
-- Data (no Fusion needed; tested in tests/test_resolve.py)
-- ---------------------------------------------------------------------------

local function os_name()
  if FuPLATFORM_WINDOWS then return "windows" end
  if FuPLATFORM_MAC then return "mac" end
  if FuPLATFORM_LINUX then return "linux" end
  if package.config:sub(1, 1) == "\\" then return "windows" end
  local p = io.popen("uname -s 2>/dev/null")
  local s = p and p:read("*l") or ""
  if p then p:close() end
  if s == "Darwin" then return "mac" end
  return "linux"
end

-- A font every machine of that system already has.
local function default_font()
  local o = os_name()
  if o == "mac" then return "Helvetica Neue", "Bold" end
  if o == "windows" then return "Arial", "Bold" end
  return "DejaVu Sans", "Bold"
end

-- A system font with the outline heart glyph (U+2661).
local function heart_font()
  local o = os_name()
  if o == "mac" then return "Apple Symbols", "Regular" end
  if o == "windows" then return "Segoe UI Symbol", "Regular" end
  return "DejaVu Sans", "Book"
end

local function days_from_civil(y, m, d)
  if m <= 2 then y = y - 1 end
  local era = math.floor(y / 400)
  local yoe = y - era * 400
  local mp = (m + 9) % 12
  local doy = math.floor((153 * mp + 2) / 5) + d - 1
  local doe = yoe * 365 + math.floor(yoe / 4) - math.floor(yoe / 100) + doy
  return era * 146097 + doe - 719468
end

local function civil_from_days(z)
  z = z + 719468
  local era = math.floor(z / 146097)
  local doe = z - era * 146097
  local yoe = math.floor((doe - math.floor(doe / 1460) + math.floor(doe / 36524)
    - math.floor(doe / 146096)) / 365)
  local y = yoe + era * 400
  local doy = doe - (365 * yoe + math.floor(yoe / 4) - math.floor(yoe / 100))
  local mp = math.floor((5 * doy + 2) / 153)
  local d = doy - math.floor((153 * mp + 2) / 5) + 1
  local m = mp < 10 and mp + 3 or mp - 9
  if m <= 2 then y = y + 1 end
  return y, m, d
end

-- "2026-11-07T14:03:21.5Z" (or with a space, or a +hh:mm offset) -> Unix seconds, UTC.
local function parse_time(s)
  if not s then return nil end
  local y, mo, d, h, mi, sec, rest =
    s:match("^%s*(%d+)%-(%d+)%-(%d+)[T ](%d+):(%d+):([%d%.]+)(.*)$")
  if not y then return nil end
  local t = days_from_civil(tonumber(y), tonumber(mo), tonumber(d)) * 86400
    + tonumber(h) * 3600 + tonumber(mi) * 60 + tonumber(sec)
  local sign, oh, om = rest:match("([%+%-])(%d%d):?(%d%d)")
  if sign then
    local off = tonumber(oh) * 3600 + tonumber(om) * 60
    if sign == "+" then t = t - off else t = t + off end
  end
  return t
end

local function format_utc(t)
  local tenths = math.floor(t * 10 + 0.5)
  local secs = math.floor(tenths / 10)
  local frac = tenths - secs * 10
  local days = math.floor(secs / 86400)
  local r = secs - days * 86400
  local y, m, d = civil_from_days(days)
  return string.format("%04d-%02d-%02d %02d:%02d:%02d.%d", y, m, d,
    math.floor(r / 3600), math.floor((r % 3600) / 60), r % 60, frac)
end

-- {{unix_time, bpm}, ...} from a heartline (or Garmin-style) GPX.
local function read_hr(path)
  local f = io.open(path, "rb")
  if not f then return nil, "can't open " .. tostring(path) end
  local text = f:read("*a")
  f:close()
  local out = {}
  for body in text:gmatch("<trkpt[^>]*>(.-)</trkpt>") do
    local t = parse_time(body:match("<time>%s*(.-)%s*</time>"))
    local hr = body:match("<[%w_]*:?hr>%s*([%d%.]+)%s*<")
    if t and hr then out[#out + 1] = {t, tonumber(hr)} end
  end
  table.sort(out, function(a, b) return a[1] < b[1] end)
  return out
end

-- Heart rate at time t, interpolated; nil when there is no data near t.
local function hr_at(s, t, max_gap)
  max_gap = max_gap or MAX_GAP
  local lo, hi = 1, #s + 1
  while lo < hi do
    local mid = math.floor((lo + hi) / 2)
    if s[mid][1] < t then lo = mid + 1 else hi = mid end
  end
  if lo <= #s and s[lo][1] == t then return s[lo][2] end
  if lo == 1 or lo > #s then return nil end
  local a, b = s[lo - 1], s[lo]
  if b[1] - a[1] > max_gap then return nil end
  return a[2] + (b[2] - a[2]) * (t - a[1]) / (b[1] - a[1])
end

-- Per-step BPM (rounded, -1 = no data) and the beats counted so far.
local function build_series(s, start_utc, seconds, step)
  step = step or 1
  local bpm, beats, total = {}, {}, 0
  local n = math.ceil(seconds / step) + 2
  for k = 0, n - 1 do
    local h = hr_at(s, start_utc + k * step)
    beats[#beats + 1] = math.floor(total * 1000 + 0.5) / 1000
    if h then
      bpm[#bpm + 1] = math.floor(h + 0.5)
      total = total + h / 60 * step
    else
      bpm[#bpm + 1] = -1
    end
  end
  return bpm, beats
end

local function lua_list(values, fmt)
  local parts = {}
  for i, v in ipairs(values) do parts[i] = string.format(fmt, v) end
  return "{" .. table.concat(parts, ",") .. "}"
end

-- Simple Expression for Text+ StyledText: the BPM at the current frame.
local function text_expression(bpm, frame0, fps, step)
  step = step or 1
  return string.format(
    "Text((function() local h=%s " ..
    "local i=math.floor((time-(%d))/(%.6f*%.6f))+1 " ..
    "if i<1 then i=1 end if i>#h then i=#h end " ..
    "if h[i]<0 then return '' end " ..
    "return string.format('%%d', h[i]) end)())",
    lua_list(bpm, "%d"), frame0, fps, step)
end

-- Simple Expression for Transform Size: 1, plus a short pulse on each beat.
local function pulse_expression(beats, frame0, fps, step, amount, length)
  step, amount, length = step or 1, amount or 0.25, length or 0.22
  return string.format(
    "(function() local b=%s " ..
    "local s=(time-(%d))/(%.6f*%.6f) if s<0 then s=0 end " ..
    "local i=math.floor(s) if i>#b-2 then i=#b-2 end " ..
    "local f=s-i if f>1 then f=1 end " ..
    "local n=b[i+1]+(b[i+2]-b[i+1])*f local p=n-math.floor(n) " ..
    "if p<%.4f then return 1+%.4f*(1-p/%.4f) end return 1 end)()",
    lua_list(beats, "%.3f"), frame0, fps, step, length, amount, length)
end

-- ---------------------------------------------------------------------------
-- Fusion
-- ---------------------------------------------------------------------------

local function set_color(tool, rgb)
  tool:SetInput("Red1", rgb[1])
  tool:SetInput("Green1", rgb[2])
  tool:SetInput("Blue1", rgb[3])
end

local function text_tool(c, name, x, y, font, style, size, rgb, text)
  local t = c:AddTool("TextPlus", x, y)
  t:SetAttrs({TOOLS_Name = name})
  t:SetInput("Font", font)
  t:SetInput("Style", style)
  t:SetInput("Size", size)
  set_color(t, rgb)
  if text then t:SetInput("StyledText", text) end
  return t
end

local function named(tool, name)
  tool:SetAttrs({TOOLS_Name = PREFIX .. name})
  return tool
end

-- Create the Heartline nodes next to MediaOut and wire them in before it.
local function build(c, font, style)
  local x, y = 0.86, 0.14
  local hx = x - 0.11
  local hfont, hstyle = heart_font()

  local out
  for _, t in pairs(c:GetToolList(false, "MediaOut") or {}) do out = t break end
  local flow = c.CurrentFrame and c.CurrentFrame.FlowView
  local ox, oy = 6, 1
  if out and flow then
    local px, py = flow:GetPos(out)
    if px then ox, oy = px, py end
  end

  local number = text_tool(c, PREFIX .. "BPM", ox - 5, oy + 2, font, style, 0.09, YELLOW)
  number:SetInput("Center", {x, y})
  local label = text_tool(c, PREFIX .. "Label", ox - 5, oy + 3, font, style, 0.03, WHITE, "BPM")
  label:SetInput("Center", {x, y - 0.065})
  local heart = text_tool(c, PREFIX .. "Heart", ox - 5, oy + 4, hfont, hstyle, 0.075, RED, "\226\153\161")
  heart:SetInput("Center", {hx, y})

  local pulse = named(c:AddTool("Transform", ox - 4, oy + 4), "Pulse")
  pulse:ConnectInput("Input", heart)
  pulse:SetInput("Pivot", {hx, y})

  local m1 = named(c:AddTool("Merge", ox - 4, oy + 2), "Merge1")
  m1:ConnectInput("Background", number)
  m1:ConnectInput("Foreground", label)
  local m2 = named(c:AddTool("Merge", ox - 3, oy + 2), "Merge2")
  m2:ConnectInput("Background", m1)
  m2:ConnectInput("Foreground", pulse)

  local overlay = m2
  local shadow = c:AddTool("Shadow", ox - 2, oy + 2)
  if shadow then
    named(shadow, "Shadow")
    shadow:ConnectInput("Input", m2)
    overlay = shadow
  end

  local final = named(c:AddTool("Merge", ox - 1, oy + 1), "Over")
  final:ConnectInput("Foreground", overlay)
  if out then
    local src = out.Input:GetConnectedOutput()
    if src then final.Background:ConnectTo(src) end
    out:ConnectInput("Input", final)
  end
  return number
end

local function ask(c, d)
  return c:AskUser("Heartline " .. VERSION, {
    {"gpx", "FileBrowse", Name = "Heartline GPX", Default = d.gpx},
    {"frame", "Text", Name = "Sync frame", Default = tostring(d.frame), Lines = 1},
    {"utc", "Text", Name = "UTC time at that frame (blank: first heart-rate sample)", Default = d.utc, Lines = 1},
    {"font", "Text", Name = "Font", Default = d.font, Lines = 1},
    {"style", "Text", Name = "Font style", Default = d.style, Lines = 1},
  })
end

local function run(c)
  local number = c:FindTool(PREFIX .. "BPM")
  local font, style = default_font()
  if number then
    font = number:GetInput("Font") or font
    style = number:GetInput("Style") or style
  end
  local attrs = c:GetAttrs()
  local first = attrs.COMPN_GlobalStart or 0
  local last = attrs.COMPN_GlobalEnd or first
  local fps = c:GetPrefs("Comp.FrameFormat.Rate") or 30

  local answer = ask(c, {
    gpx = c:GetData("Heartline.gpx") or "",
    frame = c:GetData("Heartline.frame") or first,
    utc = c:GetData("Heartline.utc") or "",
    font = font, style = style,
  })
  if not answer then return end

  local samples, err = read_hr(answer.gpx)
  if not samples then print("Heartline: " .. err) return end
  if #samples == 0 then print("Heartline: no heart rate found in " .. answer.gpx) return end
  local utc = answer.utc:gsub("^%s+", ""):gsub("%s+$", "")
  if utc == "" then
    utc = format_utc(samples[1][1])
    print("Heartline: no UTC time given, using the first heart-rate sample, " .. utc)
  end
  local sync_utc = parse_time(utc)
  local sync_frame = tonumber(answer.frame)
  if not sync_utc or not sync_frame then
    print("Heartline: write the time as 2026-11-07 14:03:21.5 (UTC) and the frame as a number")
    return
  end
  local start_utc = sync_utc + (first - sync_frame) / fps
  local seconds = (last - first + 1) / fps
  local bpm, beats = build_series(samples, start_utc, seconds)
  local covered, lo, hi = 0, 1e9, -1e9
  for _, b in ipairs(bpm) do
    if b >= 0 then covered = covered + 1; lo = math.min(lo, b); hi = math.max(hi, b) end
  end
  if covered == 0 then
    print(string.format("Heartline: the GPX has no heart rate between %s and %s UTC. Check the sync.",
      format_utc(start_utc), format_utc(start_utc + seconds)))
    return
  end

  c:Lock()
  c:StartUndo("Heartline")
  if not number then
    number = build(c, answer.font, answer.style)
  elseif answer.font ~= font or answer.style ~= style then
    for _, n in ipairs({"BPM", "Label"}) do
      local t = c:FindTool(PREFIX .. n)
      if t then t:SetInput("Font", answer.font); t:SetInput("Style", answer.style) end
    end
  end
  number.StyledText:SetExpression(text_expression(bpm, first, fps))
  local pulse = c:FindTool(PREFIX .. "Pulse")
  if pulse then pulse.Size:SetExpression(pulse_expression(beats, first, fps)) end
  c:EndUndo(true)
  c:Unlock()

  c:SetData("Heartline.gpx", answer.gpx)
  c:SetData("Heartline.frame", answer.frame)
  c:SetData("Heartline.utc", utc)
  print(string.format("Heartline: %d of %d seconds have heart rate, %d to %d bpm.",
    covered, #bpm, lo, hi))
end

local M = {
  VERSION = VERSION, parse_time = parse_time, format_utc = format_utc,
  read_hr = read_hr, hr_at = hr_at, build_series = build_series,
  text_expression = text_expression, pulse_expression = pulse_expression,
  default_font = default_font,
}

if HEARTLINE_TEST then return M end

local c = comp or (fusion and fusion:GetCurrentComp())
if not c then
  print("Heartline: run this from Workspace > Scripts > Comp with a composition open.")
else
  run(c)
end
