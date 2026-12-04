# BRIDGE(7)

## NAME

**bridge** — OpenBridge bridge display for a running COS simulation

## SYNOPSIS

```
cd samples/simulation/openbridge && npm install && npm run build      # once, and after changes
python coslaunch.py -config /path/to/cos.ini [-bridge port]
open http://localhost:8756/?own=<vessel guid>&page=conning
```

## DESCRIPTION

The bridge is a browser display of one vessel of a running simulation, built from
OpenBridge web components. The simulation serves it directly: the `BridgeServer`
network service hosts the built page and a JSON RPC endpoint (`/ws`) on one HTTP
port. Nothing else is installed or running beside COS.

The browser **polls**. On connecting it calls `Topic.subscribe`, which creates its own
queue `/Bridge/<client>`. Every 200 ms it calls `Topic.drain` on that queue and gets the
events published since its last request. Every batch the simulation publishes is copied
to each browser queue, so browsers do not compete with each other or with ZeroMQ clients.
cviz, costopic and cosservice keep using ZeroMQ on 5556/5557, unchanged.

The display is read-only. It cannot move vessels or post to rule topics.

### Pages

| Page | Shows |
|---|---|
| **Conning** | Compass (heading, course over ground, rate-of-turn dots), rate of turn, speed over ground, rudder, and a readout list |
| **Traffic** | Every other vessel: range, bearing, CPA, TCPA, SOG, COG. CPA and TCPA are **estimated by the display** by extrapolating course and speed, and the page says so |

The own ship is chosen from the list at the top, or by `?own=<guid>`. The top-bar clock
shows **simulation** time. The status indicator shows *Live*, *No new data* (nothing for
2 s; values are greyed out as not current) or *Disconnected* (the page reconnects by itself).
The dimming button opens the brilliance menu (day, dusk, night, bright palettes).

### URL parameters

| Parameter | Meaning |
|---|---|
| `own` | Guid of the own ship |
| `page` | `conning` or `traffic` |
| `ws` | WebSocket URL, when the RPC endpoint is not on the host that served the page |

## CONFIGURATION

`network.yaml` (the one under `$(CONFIG)`, normally `cos-data/config/network.yaml`):

```yaml
     - name: BridgeServer
       module: cos.subsystem.network.BridgeServer
       config: host=127.0.0.1 port=8756 max_clients=16 queue_size=256 idle_expiry=30
```

To run without the bridge, e.g. HPC batch runs, add `enable: False` to the entry.

| Key | Default | Meaning |
|---|---|---|
| `host` | `127.0.0.1` | Bind address. `0.0.0.0` lets a display on another machine connect |
| `port` | `8756` | HTTP port. **coslaunch -bridge** overrides it |
| `root` | `samples/simulation/openbridge/dist` in cospy | Built front end to serve |
| `max_clients` | `16` | Concurrent browser connections |
| `queue_size` | `256` | Events held per browser before the oldest is dropped; the page shows the drop count |
| `idle_expiry` | `30` | Seconds a browser may go without polling before its queue is removed |

### Remote access

On HPC, keep `host=127.0.0.1` and tunnel to the compute node:

```
ssh -L 8756:<node>:8756 <login host>
```

then open `http://localhost:8756/` locally.

## RPC

Requests and replies are JSON text frames on `/ws`:

```
{"id": 7, "path": "/Services/API/Topic", "m": "drain", "a": ["/Bridge/3f9c2a1b7d0e", 512]}
{"id": 7, "r": {"events": [{"m": "vessel.state", "d": [ ... ]}], "dropped": 0}}
{"id": 8, "e": "ERROR : Call not allowed from the bridge: /Services/API/Topic.push"}
```

`a` may be a list or, as in ZeroMQ requests, an object whose values are taken in order.
Only these calls are allowed:

| Path | Methods |
|---|---|
| `/Services/API/Topic` | `subscribe`, `drain` (own `/Bridge/...` queue only), `unsubscribe` |
| `/Services/API/World` | `describe` |
| `/Services/API/Vessel` | `describe` |
| `/Services/API/ObjectManager` | `get`, `find`, `exists` |

## MESSAGES

Units are SI. Angles are radians, clockwise from north. Positions are map metres with
**y growing southward**, as cviz draws them, so north is −y.

### vessel.state

Published for every vessel each motion tick, only while at least one browser is
subscribed, and only to the bridge queues (not to ZeroMQ).

| Field | Type | Unit | Source |
|---|---|---|---|
| `guid` | string | | vessel |
| `name`, `imo` | string, number | | vessel configuration; `null` when not set |
| `time` | ISO string | | simulation clock, scenario local time |
| `x`, `y` | number | m | centre of the vessel's bounding rectangle |
| `lat`, `lon` | number | ° | WGS84, from the map's georeference (`GeoReference`); `null` on a map without one |
| `north_offset` | number | rad | add to `heading`, `cog` or a map bearing to make it true; `null` without a georeference |
| `heading` | number | rad | clockwise from **map** north; equal to `cog` (no leeway model); held while stopped; `null` until the vessel first moves |
| `cog` | number | rad | direction of the velocity vector; `null` when stopped |
| `sog` | number | m/s | magnitude of the velocity vector |
| `stw` | number | m/s | `null`: not modelled |
| `rot` | number | rad/s | change of heading over simulation time since the previous tick; positive to starboard |
| `rudder`, `rudder_order` | number | rad | **estimated** by `RudderBehavior` from rate of turn and speed (below); positive to starboard; `null` while stationary or before a rate of turn exists |
| `rudder_source` | string | | `estimated` when the rudder values come from `RudderBehavior`; `null` with no rudder value |
| `propulsion` | object | | `null`: not reported by the motion models |
| `intent` | string | | the vessel's intent set |

### Georeference

`GeoReference` (`src/cos/model/environment/GeoReference.py`) reads the map's `geo.reference` rows
from `$(MAP)/land.s3db`: `map.crs` (a UTM zone), `map.origin.easting`/`northing` (map point 0,0, the
north-west corner), `map.axis.y` (`south`) and `map.unit.metres.x`/`y`. A simulation position (x, y) in
metres is easting E₀ + x and northing N₀ − y in that CRS, projected to WGS84 with `pyproj`. The World
loads it at start and logs `Georeference: …`. 19 of the 25 maps are georeferenced; `global/atlantic`
and the five Turkish maps are not, so their `lat`/`lon` stay `null`.

Map north is UTM grid north. True north differs by the grid convergence, up to 3.6° on the Norwegian
maps (0.03° at Singapore). The display adds `north_offset` to show true heading, course and bearings.

### Rudder estimate

No motion model steers by rudder, so `RudderBehavior` (`src/cos/behavior/control/RudderBehavior.py`)
infers one with a first-order Nomoto model, T·ṙ + r = K·δ, where K = K′·V/L and T = T′·L/V:

- **Order** δ = (T·ṙ + r)/K, using the rate of turn r filtered with a 5 s time constant, clamped to ±35°.
- **Angle** follows the order at the steering-gear rate, 2.5°/s.
- **L** is the ship model's length (`vehicle.model.ship.length`), or 100 m without a model.
- **T′ defaults to 0**, a steady-turn estimate. The motion models turn in steps, and T′·ṙ turns each step
  into a hard-over order. Set `rudder_t=2` in a vessel's settings when its motion is smooth.

Per-vessel overrides in `settings`: `rudder_k`, `rudder_t`, `rudder_max` (°), `rudder_rate` (°/s),
`rudder_smoothing` (s), `length` (m). Every vessel gets the behaviour unless its `behavior` names its
own `control.dynamics=`. It runs only while a browser is subscribed, and it never affects motion.
The display labels the instrument *estimated from turn*.

`vessel.move` and `weather.update` are also delivered, unchanged, as they are to ZeroMQ clients.

## FILES

| Path | Contents |
|---|---|
| `src/cos/subsystem/network/BridgeServer.py` | HTTP and RPC server |
| `src/cos/core/service/Topic.py` | `subscribe`, `drain`, `unsubscribe`, idle expiry |
| `src/cos/core/kernel/MessageQueue.py` | `/Bridge` fan-out, bounded queues |
| `src/cos/model/vehicle/Vehicle.py` | `vessel.state`; attaches `RudderBehavior` |
| `src/cos/behavior/control/RudderBehavior.py` | Rudder estimate |
| `src/cos/model/environment/GeoReference.py` | Map position ↔ GPS, true north |
| `samples/simulation/openbridge/` | Front end (Vite, TypeScript, Lit, OpenBridge 2.0.0) |
| `tests/cos/subsystem/network/test_Bridge.py` | Unit tests |

## BUGS

`vessel.traffic`, `vessel.risk` and `alert.*` are not published yet, so the traffic page
estimates CPA and TCPA itself, and there are no alerts or chart pages.

`vessel.state` speeds are as fast as the simulation moves the vessels. In the Singapore
scenario some move at 30–100 m/s, which is the scenario's trip-speed scaling, not a display
error.

Each vessel reaches the browser about 4–5 times a second, in batches from the `Publisher`.
Without a `Publisher` in `network.yaml`, events are not binned and arrive at the motion tick
rate, about 15 Hz per vessel.

## SEE ALSO

**coslaunch**(1), **cviz**(1)
