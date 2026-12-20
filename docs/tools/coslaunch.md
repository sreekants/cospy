# COSLAUNCH(1)

## NAME

**coslaunch** — start the COS simulation server

## SYNOPSIS

```
python coslaunch.py [-h | -?] [-c | -config path] [-i | -image file] [-p | -port port]
              [-b | -bridge port] [-e | -environment "KEY=value:..."]
              [-l | -list [SITES,WEATHER,TRAFFIC]]
```

## DESCRIPTION

**coslaunch** loads a simulation configuration (`cos.ini`), boots the COS
kernel with the subsystems, faculties and services it names, and runs the
simulation until interrupted with CTRL+C.

While it runs, the server accepts RPC requests on one TCP port and publishes
IPC events on the next port up. Clients such as **cviz**(1), **costopic**(1)
and **cosservice**(1) talk to it on those ports.

The first log line after the banner reports the configuration file in use:

```
(Kernel) Loading simulation from /path/to/cos.ini
```

When **-environment** overrides a variable, a warning for each override is
logged just before that line:

```
(Kernel) *** OVERRIDE TRAFFIC=ldta replaces the value in the configuration file ***
```

At start-up the world logs the map scale, the time scale and the pace (see **PACE** below):

```
(World) Map scale: 40 x 40 metres per map unit
(World) Time scale: 1 simulated s per tick (speed-up none, delta_t 0.03 s)
(World) Pace: 1x authored speeds (testing)
```

## OPTIONS

Long options can be written with one dash (`-config`) or two (`--config`),
and their value can follow as a separate argument or after `=`
(`-config=path`).

**-h**, **-?**, **-help**
: Print a usage summary and exit.

**-c** *path*, **-config** *path*
: Load the simulation from the `cos.ini` file at *path*. A relative path is
  resolved against the current directory. When omitted, **coslaunch** looks
  for `cos.ini` in the current directory, then in `$COS_CONFIG`. The program
  exits if *path* is not a file.

**-i** *file*, **-image** *file*
: Boot from a boot image: a tar archive that contains `cos.ini` at its root.
  The configuration is read from inside the image, so **-config** should not
  be given together with **-image**. The program exits if *file* is not a
  file.

**-p** *port*, **-port** *port*
: Listen for RPC requests on *port* and publish IPC events on *port*+1. This
  overrides the `port=` setting of the RPC transport in `network.yaml`. Use it
  to run more than one simulation on the same host. *port* must be a number
  between 1 and 65534.

**-b** *port*, **-bridge** *port*
: Serve the bridge display and its RPC endpoint on HTTP *port*. This overrides
  the `port=` setting of `BridgeServer` in `network.yaml` (default 8756). Use it
  with **-port** when running more than one simulation on the same host. Open
  `http://localhost:`*port*`/` in a browser; see **bridge**(7).

**-e** *settings*, **-environment** *settings*
: Override variables in the `[EnvironmentVariables]` section of `cos.ini`.
  *settings* is a list of `KEY=value` pairs separated by `:`, e.g.
  `"TRAFFIC=ldta:WEATHER=clearsky"`. Keys are case-insensitive. A value may
  contain commas (`TRAFFIC=ldta,fleet`) but not `:`. The overrides are
  applied before the variables are resolved, so variables derived from them,
  such as `SCENARIO`, use the new values. A key not in `cos.ini` is added.
  Quote *settings* on the command line. The program exits if a setting is not
  of the form `KEY=value`.

**-l** [*keys*], **-list** [*keys*]
: Print the scenario values the `cos.ini` supports, then exit without
  starting a simulation. *keys* is a comma list of `SITES`, `WEATHER` and
  `TRAFFIC`, given after a space or `=` (`-list=WEATHER,TRAFFIC`); without
  it, all three are printed. The values are read from the data the run
  would load, for the site the `cos.ini` names, after **-environment**:

  - `SITES`: each `config/simulation/<country>/<location>` that also has a
    map folder, with its number of weather and traffic values; simulation
    folders without a map are listed as not runnable.
  - `WEATHER`: each folder at the `$(WEATHER)` position of the databases the
    enabled modules of `[Environment] Weather` name, kept only if every one
    of those databases exists.
  - `TRAFFIC`: the `scenario=` tags of the enabled vessels in the site's
    vessel database, each with the number of vessels it loads (`count=N`
    counts N). Vessels with no tag load in every scenario and are counted
    apart; `enabled=0` vessels are counted as disabled.

  The value set in the `cos.ini` is marked `*`. The last line gives the
  vessels the current TRAFFIC loads, by the engine's own matching rule. A tag
  is matched as a substring of the TRAFFIC value, so when one tag is part of
  another (`imazu1`, `imazu10`) a note says which also loads which. Any
  problem with the current site, WEATHER or TRAFFIC is printed as a
  `problem` line.

## SCENARIO VARIABLES

These variables in the `[EnvironmentVariables]` section of `cos.ini` select what is simulated. Any of them can
be overridden with **-environment**.

**COUNTRY**, **LOCATION**
: The location, as `config/simulation/`*COUNTRY*`/`*LOCATION* and `config/map/`*COUNTRY*`/`*LOCATION*.

**WEATHER**
: The weather type, a folder under `config/weather/`*COUNTRY*`/`*LOCATION*`/`: `clearsky`, `cloudy`,
  `foggy`, `heavyrain`, `highsea`, `hurricane`, `lightrain`, `snow` or `wind`.

**TRAFFIC**
: Comma-separated traffic levels. A vessel is active when one of its `scenario=` tags matches one of them:
  `ldta`, `mdta`, `hdta` (low, medium, high density), `rdta`, `fleet`. A vessel without tags is always active.

**CASE**
: Case number, used in `SCENARIO` to tell runs of one scenario apart.

**PACE**
: Speed factor for vessel traffic. Default `1`. Not set in `cos.ini`; give it with **-environment**.
  - `1` is **testing**. Vessels sail at their authored speeds, which the scenario data keeps within 3 times each
    vessel's regular speed (the ship model's `service_speed`).
  - Above 1 is **modelling**. Trip speeds, `fishing()` speeds, initial velocities and fleet swarm speeds are
    multiplied by *PACE*. Distances, positions and the clock are unchanged.
  - Whatever *PACE*, no vessel sails faster than 50 times its regular speed (15 m/s for a vessel without a ship
    model); faster legs are capped and logged as `(Pace) <vessel>: <n> leg(s) capped`.
  - Collision avoidance (`collision_avoidance.spmpc`) is switched off when *PACE* is not 1.
  - *PACE* must be a number in (0, 50]. Given with **-environment**, any other value makes **coslaunch** exit
    with status 255. Set in `cos.ini` instead, it is checked only when the world loads, which then fails with
    `Failed to load [cos.subsystem.world.World]: Scales: PACE must lie in (0, 50]`.

**SIMULATION**, **MAP**, **SCENARIO**
: Derived from the variables above. Override them only to point a location at another folder, as
  `po/gdansk-coverage` does.

## ENVIRONMENT

**COS_ROOT**
: Root of the COS installation. `cos.ini` files refer to it as `$(COS_ROOT)`.

**COS_CONFIG**
: Configuration directory. It is searched for `cos.ini` when **-config** is not
  given, and `cos.ini` files refer to it as `$(COS_CONFIG)`.

The `cos` package (under `src/`) must be importable.

## FILES

`cos.ini`
: The simulation configuration. It names the folders, scenario variables and
  the YAML files that define each subsystem.

`$COS_CONFIG/network.yaml`
: Configures the RPC broker. Its `config:` line selects the transport and
  may set `port=`. The default port is 5556.

## EXIT STATUS

**0**
: Normal shutdown after CTRL+C, or after help was printed. An unrecognised
  option also prints help and exits with 0.

**1**
: With **-list**: the current site, WEATHER or TRAFFIC cannot run (see the
  `problem` lines).

**255**
: The configuration file, image file or port given on the command line is
  invalid, a **-environment** setting is not of the form `KEY=value`, or its
  **PACE** is not a number in (0, 50].

## EXAMPLES

Run the default configuration from the configuration directory:

```
cd $COS_CONFIG && python $COS_ROOT/apps/coslaunch/coslaunch.py
```

Run a specific scenario:

```
python coslaunch.py -config $COS_ROOT/config/simulation/no/alesund/cos.ini
```

Run a scenario with a different traffic model and weather than its
`cos.ini` sets:

```
python coslaunch.py -config $COS_ROOT/config/simulation/no/trondheim/cos.ini \
    -environment "TRAFFIC=ldta:WEATHER=clearsky"
```

Run a scenario at ten times its testing speed, to watch traffic develop faster in **cviz**(1):

```
python coslaunch.py -config $COS_ROOT/config/simulation/no/trondheim/cos.ini -environment "PACE=10"
```

List what a site supports, and check an override before launching it:

```
python coslaunch.py -config $COS_ROOT/config/simulation/global/atlantic/cos.ini -list
python coslaunch.py -config $COS_ROOT/config/simulation/no/trondheim/cos.ini \
    -environment "WEATHER=foggy:TRAFFIC=hdta" -list && \
python coslaunch.py -config $COS_ROOT/config/simulation/no/trondheim/cos.ini \
    -environment "WEATHER=foggy:TRAFFIC=hdta"
```

Run a second simulation next to one already on the default ports, then
attach a visualiser to it:

```
python coslaunch.py -config /path/to/cos.ini -port 6556 -bridge 6756
python ../cviz/cviz.py host localhost:6556
```

(add `-v 3d` for the 3D view) and open the bridge display at `http://localhost:6756/`.

## BUGS

**-d** is accepted but has no effect.

**costopic**(1) and **cosservice**(1) always connect to port 5556 on
`localhost`, so they cannot reach a server started with a different **-port**.

## SEE ALSO

**cviz**(1), **costopic**(1), **cosservice**(1), **bridge**(7) (`docs/tools/bridge.md`); **sim.sh**, which runs a
cos-data location by name (`cos-data/docs/sim.md`)
