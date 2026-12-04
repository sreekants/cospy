# CVIZ(1)

## NAME

**cviz** — visualise a running COS simulation

## SYNOPSIS

```
python cviz.py [-h | -?] [-v 2d|3d] [host hostname:port]
```

## DESCRIPTION

**cviz** opens a window that draws the map, the zones and the vessels of a
simulation started with **coslaunch**(1), either as a 2D map (pygame) or as a 3D
scene (threepp). It uses two connections to the server:

- RPC requests to *hostname*:*port* (default `localhost:5556`), used to
  fetch the map and the world;
- a subscription to IPC events on *hostname*:*port*+1 (default
  `localhost:5557`), which moves the vessels and updates the weather.

The 2D view must be run from **cviz**'s own directory, because it loads images
and sounds from the relative paths `img/` and `audio/`. The 3D view loads
nothing from the working directory.

## THE 3D VIEW

The 3D view builds its scene once from the world description and then moves it
with the same `vessel.move` events the map uses:

- land polygons are raised 12 m, since the maps carry no elevation;
- zones (harbours, fairways, TSS lanes) are outlined on the water, in the
  colours the map uses;
- each vessel gets a hull and an accommodation block sized from the length,
  breadth and draft in its ship model file, with the block placed for its
  class (aft on tankers and container ships, midships on ferries). The file is
  the one its settings name (`ship.model=$(CONFIG)/vehicle/ship/<class>.yaml`),
  read from this machine's `COS_CONFIG`, since the server sends no dimensions;
- a vessel's heading follows its velocity, and it eases onto each reported
  position over about a quarter of a second.

The deck camera stands just forward of the selected vessel's bridge, at eye
height above its top deck. A line at the top of the window shows the
scenario clock, the selected vessel, its class and length, its speed, course
and intent.

The view renders with OpenGL and needs the `threepp` package
(`pip install threepp`). The sea is a flat plane: vessels do not heave, roll or
pitch, and weather is not drawn.

## OPTIONS

**-h**, **-?**, **-help**
: Print a usage summary and exit.

**-v** *view*, **--view**=*view*
: `2d` (the default) draws the map with pygame. `3d` renders the world in 3D
  with threepp; see THE 3D VIEW. Any other value is an error.

## COMMANDS

**host** *hostname*:*port*
: Connect to the server at *hostname* and RPC port *port*, and receive events
  on *port*+1. It must come after any options. Use it to reach a remote
  server, or one started with `coslaunch -port`.

## CONTROLS

| Key | Action |
|---|---|
| Arrow keys | Pan the map for as long as the key is held |
| **+** / **=** | Zoom in while held |
| **-** | Zoom out while held |
| CTRL+Z | Show or hide zones (TSS, fairways, harbours, …) |
| CTRL+D | Show or hide the debug information box |
| ESC | Quit |

In the 3D view (zones toggle with Z alone, not CTRL+Z):

| Key | Action |
|---|---|
| C | Camera: orbit (whole map), chase (selected vessel), deck (its bridge) |
| N, TAB / P | Next / previous vessel |
| Arrow keys | Deck camera: look around; SPACE looks ahead again |
| Z | Show or hide zone outlines |
| Mouse | Orbit and chase cameras: drag to orbit, scroll to zoom |
| ESC | Quit |

## ENVIRONMENT

The 2D view reads no environment variables: the map and the world are fetched
from the server over RPC. The 3D view reads ship model files from `COS_CONFIG`
(default `$COS_ROOT/config`). The `cos` package (under `src/`) must be
importable.

## EXAMPLES

Visualise a simulation on the local machine:

```
cd $COS_ROOT/apps/cviz && python cviz.py
```

Visualise a simulation started with `coslaunch -port 6556`:

```
python cviz.py host localhost:6556
```

Visualise it in 3D:

```
python cviz.py -v 3d host localhost:6556
```

Visualise a simulation on another machine:

```
python cviz.py host simhost.example.org:5556
```

## FILES

`apps/cviz/app.py` maps each view to the module and class of its world and
imports only the one asked for, so the 2D view does not need threepp and the
3D view does not need pygame.

| Path | Contents |
|---|---|
| `src/cos/tools/cviz/` | The 2D world (`VirtualWorld`), the 3D world (`VirtualWorld3D`), the procedural vessel models (`HullBuilder`), the ship model reader (`ShipClass`), the event agent (`RPCAgent`) and `Dispatcher`, which both views use |
| `src/cos/ui/game/` | The pygame sprites the 2D view draws |

## BUGS

**-d** is accepted but has no effect. **-i** takes an argument that is ignored.

On a machine without an audio device, the 2D view raises `pygame.error: mixer
not initialized` when it quits.

## SEE ALSO

**coslaunch**(1), **costopic**(1), **cosservice**(1)
