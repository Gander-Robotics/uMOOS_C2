# Configure

All configuration is in the mission's `ProcessConfig = uMOOS_C2` block.
`uMOOS_C2 -e` prints an example block. Every line uMOOS_C2 does not use,
cannot parse, or treats as superseded is listed in its appcast, so check
the appcast after changing the block.

## What carries over from pMarineViewer

The whole `ProcessConfig = pMarineViewer` vocabulary parses unchanged:

- node reports (`node_report_variable`, `node_report_unc`) and all
  `VIEW_*` geometry
- appcasting and realmcasting, with `watch_cluster` and
  `realmcast_channel`
- `scope`, `button_N`, `action` / `action+`, `cmd` (the command folio)
- `left_context[...]` / `right_context[...]` with the `$(XPOS)`-style
  macros
- `beat_flag`, `connection_posting`, `mission_hash_var`, `mhash_short_var`
- `stale_*`, `vehicles_*`, `trails_*`, `vcolor`, `ignore_name`,
  `match_name`, `marker`, `op_vertex`
- `tiff_file` images and `.info` georeferencing
- the incoming `PMV_CENTER`, `PMV_CLEAR`, `PMV_MENU_CONTEXT`,
  `TRAIL_RESET`, `BLOCK_HEARTBEAT`, `RESET_MHASH`, and the posts
  `MISSION_HASH`, `MHASH`, `REGION_INFO`, `HELM_MAP_CLEAR`, `PMV_CONNECT`

Lines that only shaped pMarineViewer's window are accepted and reported as
superseded: `set_pan_x/y`, `zoom`, font sizes, color schemes, pane
widths, `full_screen`, `hash_*`, `back_shade`, `refresh_mode`,
`content_mode`, `center_view`. Remove them when convenient.

### Differences from pMarineViewer

- **Last line wins.** For a key that takes one value, the last line in
  the block wins (pMarineViewer applies the block in reverse, so the first
  wins there). Repeatable keys accumulate in file order.
- **Positions.** `position_source = latlon` (the default) places a
  vehicle by its report's LAT/LON and recomputes X/Y. A report's own X/Y
  and LAT/LON can disagree by about a meter when its producer used the
  C++ iterative inverse, and by more when it used the spherical local grid.
  `position_source = xy` places vehicles exactly where pMarineViewer does.
  `src/uMOOS_C2/tools/replay_check.py` shows the disagreement in a log.
- **Images.** Image overlays are placed by their `.info` corners in the
  map's projection, which is more accurate than pMarineViewer's linear
  stretch (about 10 m off at 500 m from the MIT datum). Unknown `.info`
  keys are warnings.
- **Grids.** `VIEW_GRID` and `VIEW_GRID_DELTA` are drawn; between full
  posts the color range follows the current cell values. `GRID_CONFIG` and
  `GRID_DELTA` are accepted and not drawn.
- **Fixed, not ported:** `PMV_CLEAR` shape-type matching, seglists that
  could not be cleared, active-vehicle cycling, toggles with no effect,
  non-convex polygons drawn open, vectors and wedges ignoring `duration`,
  pulses never removed, a heartbeat every iteration, and the mission-hash
  interval measured in warped time.

## Keys added by uMOOS_C2

```
web_bind = 0.0.0.0              // address the web server listens on
web_port = 8800
open_browser = true             // open this machine's browser at startup
operator_password = takecontrol!   // unlocks control on other devices (operator_token is an alias)
allow_remote_operators = true   // false: only browsers on this machine can post
local_operator = host           // host, loopback or none; see network.md
frame_rate = 10                 // updates per second to each browser, at most 30

start_view = lat=42.3584, lon=-71.0876, zoom=16   // default: the origin at start_zoom
start_zoom = 16
fit_buffer = 0.3                // Fleet fit: fraction of the fleet's extent added around it
fit_min_span = 100              // Fleet fit never zooms tighter than this many meters
device_position_var = GNSS_STATE   // lat=,lon= source for the Me button

basemap = esri_sat              // repeatable; the first is the default
basemap = all                   // offer every catalog layer in Layers
overlay = openseamap            // tile overlays that start on
image   = MIT_SP.tif            // alias of tiff_file; repeatable
show_images = false             // true: draw tiff_file / image overlays

position_source = latlon        // or xy
trails_seconds = 600            // trail time window, in addition to trails_length
modifier_key = alt              // alt, ctrl, shift or meta: modifier+click opens the context menu

button_1x1 = DEPLOY # DEPLOY_ALL=true # color=light_green
context = name=survey, confirm=true, post=SURVEY_UPDATE_ALL=points=$[POLYGON]
dash  = ...                     // uDashFast: dashboards.md
graph = ...                     // uGraphViz: graphs.md

theme = auto                    // dark, light or auto (follow the device)
theme_dark  = graphite
theme_light = solarized-light
font_sans = system-ui, sans-serif
font_mono = Menlo, Consolas, monospace

scene3d = ../worlds/boston      // site directory for the 3D view (key 3)
vehicle_model = type=heron, file=models/heron_lod1.glb   // or name=<vname>; scale=, yaw=, z= optional

history_seconds = 1800          // graph history: graphs.md
mission_hash_var = off          // when another app already publishes the hash
```

Commas inside parentheses, braces or double quotes do not split a line, so
`title=Track (x,y)` and `init={a=1,b=2}` are one field each.

## Buttons

Buttons sit in a grid under the map. `button_<row>x<col>` places a button
in that cell. pMarineViewer's `button_N` (by number or word) fills two
rows column by column, 1 over 2, 3 over 4, as pMarineViewer does. Both
forms can be mixed.

```
button_1x1 = DEPLOY  # DEPLOY_ALL=true # MOOS_MANUAL_OVERRIDE_ALL=false # color=light_green
button_2x1 = ALLSTOP # DEPLOY_ALL=false # color=red
button_2x8 = STN_RCLK # STATION_UPDATE=station_pt=$[RCLICK_LOCAL_X],$[RCLICK_LOCAL_Y]
```

`color=` takes any MOOS color: a name (`light_green`, `DarkOrange`),
`hex:ff,88,00`, or `0.2,0.4,0.6`.

## Contexts

A context is a named group of posts offered in the map's right-click
menu. pMarineViewer's forms and a new single-line form are both accepted:

```
left_context[goto]    = WAYPOINT_UPDATE_$[UP_VNAME_CLOSEST] = points=$[XPOS],$[YPOS]
left_context[goto]    = AUTONOMY_MODE_$[UP_VNAME_CLOSEST] = GOTO
right_context[note]   = RANGE_NOTE = brg=$[BRG],dist=$[DIST]
context = name=return_point, confirm=true, post=RETURN_UPDATE=point=$[XPOS],$[YPOS]
```

The menu lists every context in config order, whether it was written as
left or right; runtime `PMV_MENU_CONTEXT` posts add more. `confirm=true`
shows the expanded posts before sending. `merge=true` and `base=` work as
they do on dash lines (see [dashboards.md](dashboards.md)): a click that
moves a survey center keeps the rest of the survey.

### Drawn contexts

The macro decides what the operator does before the post:

| Macro | The operator draws | It becomes |
|---|---|---|
| `$[SEGLIST]` | a line, vertex by vertex | `pts={x1,y1:x2,y2:...}` |
| `$[POLYGON]` | a polygon | `pts={x1,y1:x2,y2:...}` |
| `$[RADIUS]` | a circle from the pinned center | the radius in meters |

```
left_context[transit] = WAYPOINT_UPDATE = points=$[SEGLIST]
left_context[transit] = AUTONOMY_MODE = GOTO
left_context[survey]  = SURVEY_UPDATE = points=$[POLYGON]
left_context[zone]    = VIEW_CIRCLE = x=$[XPOS],y=$[YPOS],radius=$[RADIUS],label=zone
```

The `pts={...}` form is what BHV_Waypoint `points=` and `VIEW_SEGLIST` /
`VIEW_POLYGON` take. A context uses at most one of the three.

## Macros

Contexts take every macro below, in both `$()` and `$[]` forms. Buttons,
actions and `cmd` entries take `VNAME` and `UP_VNAME` in variable names,
`UTC`, `BIX`, and the stored clicks and cursor.

| Macro | Value |
|---|---|
| `XPOS` `YPOS`, `LOCAL_X` `LOCAL_Y` | the pinned point in local meters (`X` `Y`: rounded to the meter) |
| `LAT` `LON` `LATLON` | the pinned point in degrees |
| `VNAME` `UP_VNAME` | the active vehicle (upper case for `UP_`) |
| `VNAME_CLOSEST` `UP_VNAME_CLOSEST` | the vehicle closest to the pinned point |
| `BRG` `DIST` | bearing and distance from the active vehicle to the pinned point (`HDG` is the same as `BRG`) |
| `IX` `BIX` `UTC` `LABEL` | click counter, button counter, UTC time, label of the clicked object |
| `SEGLIST` `POLYGON` `RADIUS` | drawn geometry (above) |
| `ZOOM` `M_PER_PX` `CANVAS_*` `WINDOW_*` | the map view at the pinned point |
| `LCLICK_<FIELD>` `RCLICK_<FIELD>` `CURSOR_<FIELD>` | the stored last left click, last right click and cursor |

`VNAME` macros also work inside variable names
(`STATION_$[UP_VNAME_CLOSEST] = true`). Values that are numbers post as
doubles, quoted strings lose their quotes, and everything else posts as a
string.

The stored points have the fields `LAT`, `LON`, `LOCAL_X`, `LOCAL_Y`,
`CANVAS_LEFT_PX`, `CANVAS_TOP_PX`, `CANVAS_LEFT_PCT`, `CANVAS_TOP_PCT`,
`WINDOW_LEFT_PX`, `WINDOW_TOP_PX`, `CANVAS_WIDTH_PX`, `CANVAS_HEIGHT_PX`,
`ZOOM`, `M_PER_PX`, `HIT` (the label under the click) and `UTC`. A post
that names a click that has not happened yet is refused and logged.

## Basemaps and images

Basemaps by name, grouped as in the Layers panel:

| Group | Names |
|---|---|
| Imagery | `esri_sat`, `usgs_imagery`, `usgs_imagery_topo` |
| Street | `osm`, `esri_street`, `esri_natgeo`, `esri_light_gray`, `esri_dark_gray` |
| Topo and relief | `esri_topo`, `opentopo`, `usgs_topo`, `esri_hillshade`, `usgs_relief` |
| Ocean and bathymetry | `esri_ocean`, `gebco`, `gmrt`, `emodnet` (Europe) |
| Charts | `noaa_enc` (NOAA chart WMS) |
| Overlays | `openseamap`, `esri_places`, `esri_transport`, `esri_ocean_ref`, `usgs_hydro` |

`usgs_*` cover the US only. With no `basemap` line the map uses `osm`.
The server fetches and caches tiles (see
[install.md](install.md#offline-maps)).

`tiff_file` and `image` lines are accepted and not drawn unless
`show_images = true`. They are found like pMarineViewer finds them
(`IVP_IMAGE_DIRS`, the MOOS-IvP `ivp/data` tree on `PATH`, the current
directory, the mission directory), placed by their `.info` file, and given
an opacity slider in Layers. Images over 16 megapixels are tiled on
demand.

## Themes and fonts

Each mode maps to one palette in `umoos_c2/static/themes.json`:

| Palette | Mode | For |
|---|---|---|
| `graphite` | dark | the default, indoors |
| `solarized-dark` | dark | lower-contrast dark |
| `ember` | dark | night, low blue |
| `solarized-light` | light | daylight |
| `paper` | light | full sun, maximum contrast |

General text uses the system UI font; appcasts, realmcasts, scope values
and readouts use a fixed-pitch font. `font_sans` and `font_mono` take any
CSS font stack. A new palette added to `themes.json` can be named in the
configuration.
