# uMOOS_C2 documentation

uMOOS_C2 is a browser C2 console for MOOS-IvP. It runs on the shoreside
as a MOOS app, reads pMarineViewer configuration blocks unchanged, and
serves the map, appcasts, buttons, contexts, dashboards and graphs to any
browser that can reach it.

| Page | Covers |
|---|---|
| [install.md](install.md) | Requirements, building, `PATH`, checking the install, updating |
| [run.md](run.md) | Putting uMOOS_C2 in a mission, the example missions, survey mode, using the page, keys, troubleshooting |
| [configure.md](configure.md) | The `ProcessConfig = uMOOS_C2` block: what carries over from pMarineViewer, what is new, buttons, contexts and macros, basemaps, themes |
| [network.md](network.md) | Connecting other devices, hosting a hotspot, taking control from a phone or tablet, roles, the touch layouts |
| [dashboards.md](dashboards.md) | uDashFast: real-time controls from `dash =` lines |
| [graphs.md](graphs.md) | uGraphViz: time and state-space graphs from `graph =` lines |
| [plugins.md](plugins.md) | Writing your own uDashFast plugins: generate, edit, check, load, test, license |

Order for a first install: install, run (start with
`missions/02_c2_single`), then network to open it from a tablet.

Other references in the repository:

- `missions/README`: the example missions and a step-by-step testing guide
- `AGENTS.md`: the plugin interface, written for AI coding agents
- `CONTRIBUTING.md`: contribution terms
- `LICENSE`, `NOTICE`: AGPLv3 with the plugin exception; third-party credits
