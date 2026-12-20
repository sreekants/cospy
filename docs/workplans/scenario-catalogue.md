# Work plan: asking a cos.ini which scenarios it supports

Status: done 2026-12-20, uncommitted for review. See §6 for what was built and how it differs from the plan.

## 1. Problem

A run is chosen by the `[EnvironmentVariables]` of a `cos.ini`: COUNTRY, LOCATION, WEATHER, TRAFFIC
and CASE. Nothing tells a user which values a site supports. They are spread across the data:

| Variable | Where its values live | Rule the engine applies |
|---|---|---|
| COUNTRY, LOCATION | `config/simulation/<country>/<location>/` with `config/map/<country>/<location>/` | both folders must exist (`ScenarioGenerator.validate`) |
| WEATHER | `config/weather/<country>/<location>/<weather>/` | every database the enabled modules of `weather.yaml` name must exist |
| TRAFFIC | the `scenario=` tags in the site's `vessel.s3db` (`vessel.yaml`: `database: $(SIMULATION)/vessel.s3db`) | `Actor.match_scanario`: a vessel loads if one of its tags is a substring of one of the comma-separated TRAFFIC values; a vessel with no tag loads always; `enabled=0` never loads |
| CASE | free (replicate number) | — |

`ScenarioGenerator` hard-codes WEATHER and TRAFFIC lists that do not match the data, as of
2026-12-20 in cos-data:

- `vdta` and `seasonal` are tags at no site, and `ctz` only in `global/atlantic`, so a sweep launches
  runs with only the untagged vessels;
- `fleet` and `imazu01…22` are not in the list, so they are never swept;
- `po/gdansk-coverage` has no weather folder, so `validate()` refuses any sweep that includes it.

## 2. Decisions (agreed)

1. **Discover from data.** The values are read from the files the run would load, with the engine's
   own rules, so the answer cannot drift from the data. No declared list in `cos.ini`.
2. **Interface: `coslaunch -list [KEY,...]`.** Prints and exits without booting the kernel.
3. **Scope: the cos.ini's own site**, with COUNTRY/LOCATION taken from the file or from
   `-environment`; `-list SITES` lists every site.
4. **ScenarioGenerator uses the same discovery** and sweeps each site's own values.
5. A TRAFFIC value is available when at least one enabled vessel carries the tag.
6. A site with no runnable weather is listed and flagged, not hidden.

## 3. Design

### 3.1 `src/cos/cluster/runtime/Catalogue.py` (new)

```
Catalogue(inifile, environment=None)
    .settings          resolved Folders + EnvironmentVariables (overrides applied first)
    .site              (COUNTRY, LOCATION)
    .configdir         resolved CONFIG
    .sites()           [(country, location)] with simulation and map folders
    .weathers(site=None)   [name] runnable at the site, sorted
    .traffic(site=None)    Traffic: tags {tag: vessels}, untagged, disabled, overlaps
    .loads(traffic, site=None)  vessels a TRAFFIC value loads (engine rule)
    .check()           problems with the cos.ini's current WEATHER / TRAFFIC
    .report(keys)      text for coslaunch -list
```

- **Settings.** Reuse `ScenarioGenerator.settings()` on the cos.ini text after the
  `-environment` overrides are written into `[EnvironmentVariables]`, exactly as `Configuration`
  does, so SIMULATION, MAP and SCENARIO follow the override.
- **Sites.** Reuse `ScenarioGenerator.sites(configdir)`, keeping only pairs that also have a map
  folder (the condition `validate()` enforces).
- **Weather.** For a site, take the `database:` templates of the enabled modules of the
  `[Environment] Weather` file (the same parse as `ScenarioGenerator.weather_databases`), resolve
  everything except `$(WEATHER)`, list the folders at the `$(WEATHER)` position, and keep each
  candidate for which every database exists. Works for any weather.yaml layout, not only
  `weather/<cc>/<loc>/<w>/environment.s3db`.
- **Traffic.** Read `vessels(settings, enabled)` from the database named by the `[Actors]` vessel
  file (`$(SIMULATION)/vessel.s3db`). For each enabled row, parse `scenario=` with `ArgList`.
  Count vessels per tag, counting a `count=N` row as N vessels. Untagged rows are reported as
  loaded in every scenario. Disabled rows are counted apart.
- **Overlaps.** The engine matches by substring. Report each pair where one tag is a substring of
  another (`imazu1` ⊂ `imazu10`): requesting the longer one also loads the shorter one's vessels.
- **loads(traffic).** Calls `Actor.match_scanario` so the count is the engine's, not a copy of its
  rule.
- **check().** Flags the current WEATHER if it is not runnable, each TRAFFIC value that loads no
  tagged vessel, and a site with no simulation or map folder.

### 3.2 `apps/coslaunch/coslaunch.py`

- New option `-l | -list [KEYS]`, KEYS a comma list of `SITES, WEATHER, TRAFFIC`, default all.
  Since getopt needs a fixed arity, `-list` takes an optional value via `-list=KEYS`, or the bare
  word, and `-list KEYS` when the next argument is not an option.
- Runs after `-c` and `-e` are parsed; prints `Catalogue.report()`; exits 0, or 1 when `check()`
  finds a problem with the current values (so scripts can test a cos.ini before launching).
- Without `-c`, the cos.ini is found as the launcher does: `./cos.ini`, then `$COS_CONFIG/cos.ini`.

Output (illustrative):

```
cos.ini   /…/config/simulation/global/atlantic/cos.ini
site      global/atlantic
WEATHER   clearsky* cloudy foggy heavyrain highsea hurricane lightrain snow wind
TRAFFIC   ctz(10) fleet(20) hdta(24) imazu01(2) … ldta*(…)
          untagged, in every scenario: 0   disabled: 0
current   WEATHER=clearsky TRAFFIC=ldta,fleet loads 30 vessels
```

`*` marks the value set in the cos.ini.

### 3.3 `src/cos/cluster/runtime/ScenarioGenerator.py`

- New `ScenarioGenerator.catalogue(inifile, weathers=None, traffic=None, environment=None)`
  returns a scenarios mapping with one paired dimension
  `("COUNTRY","LOCATION","WEATHER","TRAFFIC")` holding only the combinations each site supports.
  The existing permutation, select, shuffle, validate, replicate and manifest code is unchanged:
  paired dimensions already exist for COUNTRY/LOCATION.
- `weathers` / `traffic`, when given, restrict the sweep to those values at each site that supports
  them; a value no site supports raises `ValueError`.
- `__main__` switches to `catalogue()`. Case ids are unchanged because they hash SCENARIO, which
  is still built from the same four values.

### 3.4 Tests

- `tests/cos/cluster/runtime/test_Catalogue.py` (new), on a temporary config tree built in the
  test: two sites, one without a map; weather folders with and without their database; a
  vessel.s3db with tagged, untagged, disabled and `count=` rows and an overlapping tag pair;
  `-environment` overrides; `check()` outcomes; `loads()` against `Actor.match_scanario`.
- `test_ScenarioGenerator.py`: new cases for `catalogue()` (no unsupported value is generated,
  restriction, unknown value raises); existing tests keep passing.
- Command check: `coslaunch -c …/global/atlantic/cos.ini -list` and on `no/trondheim`, and a bad
  `-environment "WEATHER=nosuch"` exiting 1.

### 3.5 Docs

- `docs/tools/coslaunch.md`: the `-list` option, exit status 1, an example.
- `docs/guide/sweeps.md`: the sweep now takes each site's values from its data.
- cos-data `docs/overview.md`: one paragraph pointing at `coslaunch -list`.

## 4. Steps

1. Catalogue.py and its tests.
2. coslaunch `-list`.
3. ScenarioGenerator `catalogue()` and tests.
4. Run unit tests (new and the full suite, compared with the known failing set) and the command
   checks on cos-data.
5. Docs.
6. Report: files changed, test results, what the catalogue shows across the 27 cos-data sites.

## 5. Out of scope

- Changing `Actor.match_scanario` from substring to exact matching (would remove the overlap
  hazard; flagged, not changed).
- Descriptions for tags (`hdta = high density`): possible later from an optional table.

## 6. Outcome (2026-12-20)

Built as planned, with these differences:

- `ScenarioGenerator.sites()` now also requires the map folder. Before, it returned `in/mumbai`,
  `lk/columbo` and `po/gdansk-coverage`, which `validate()` then refused, so any sweep over all
  cos-data sites failed. `Catalogue.incomplete_sites()` lists them for `-list SITES`.
- `ScenarioGenerator.catalogue()` also takes `country=`.
- `test_ScenarioGenerator.py` now builds its sweep with `catalogue()`; its hard-coded lists named
  traffic no site has and sites with no map.
- `apps/coslaunch/README` holds only a generated one-liner, so the option is documented in
  `docs/tools/coslaunch.md` instead.

Results on cos-data:

- 24 runnable sites, 9 weather types each; 3 simulation folders without a map.
- Full sweep: 1,287 combinations, all passing `validate()`; `traffic=['hdta','mdta','ldta']` gives 648.
- `be/antwerp` and `de/hamburg` have no `fleet` tag (their fleet rows are disabled).
- `global/atlantic` carries `vdta` and `seasonal` (10 vessels each) and the zero-padded `imazu01…22`;
  no tag overlaps at any site.

Tests: `test_Catalogue.py` (12) and the cluster tests (30 in all) pass with a root that holds both
cospy's `templates/` and cos-data's `config/`. Full suite with `COS_ROOT` at cos-data: 587 run,
no new failures; the 7 pre-existing `test_ScenarioGenerator` errors (template missing under that
root) now show as one `setUpClass` error.
