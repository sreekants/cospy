# SB-MPC: scenario-based model predictive collision avoidance

State of the implementation on 4 December 2026. Design and requirements: `bugs/SBMPC.SPEC.md`.
Test plan: `bugs/SBMPC.TEST.SPEC.md`. First run results: `~/projects/evidence-20261204-sbmpc/REPORT.md`.

## What it is

SB-MPC steers and slows a planned vessel to avoid other vessels. It follows Johansen et al. (2016).

Every few seconds it tries a fixed set of candidate commands. Each candidate is a course offset combined with a speed
factor. It predicts where own ship and every target would go for two minutes, scores each candidate, and applies the
cheapest one to the vessel's planned velocity.

## Where it lives

| Part | File |
|---|---|
| Solver | `src/cos/behavior/control/ScenarioBasedModelPredictiveControl.py` (`ScenarioBasedModelPredictiveControl`, `Limits`, `Plan`) |
| Pipeline step | `src/maritime/behavior/vessels/VesselManeuvers.py` (`collision_avoidance_spmpc`, `colav_solver`, `colav_plan`, `colav_blocked`) |
| Step registration, build check | `src/maritime/behavior/vessels/VesselPipeline.py` |
| Ship model section | `src/cos/behavior/motion/VesselModel.py` (`model.colav`) |
| Intents | `src/maritime/behavior/vessels/VesselActions.py` |
| Wrapper for the `CONTROL_COLAV` slot | `ScenarioBasedModelPredictiveControlBehavior`. Not used: the pipeline step replaces it |

The solver is committed (9cbfdf0). The pipeline integration is uncommitted.

## How it runs

1. `PlannedVesselBehavior.move()` runs the ship model's `pipeline.ops`. `collision_avoidance.spmpc` takes the velocity
   that path following and the earlier steps produced as the **nominal** command.
2. Every `replan` simulated seconds the step:
   - collects the vessels within `range` (`Map.get_nearest`);
   - builds the own-ship limits from the ship model (`max_yaw_rate`, `momentum`, seconds per tick);
   - calls the solver.
3. The solver returns `(offset, factor, cost, risk)`. The step holds that decision until the next plan.
4. On every tick the step applies the held decision to the current nominal command:
   - course = nominal course + offset;
   - speed = nominal speed × factor.
5. `apply_momentum` then applies the ship's inertia and turn-rate limit.
6. The `collision_avoidance` postop declares the manoeuvre as intents for Rule 8.

The step passes the nominal command through, and resets the decision, when the nominal speed is below 0.1 m/s, the
vessel is anchored, moored, fastened or aground, or the run's `PACE` is not 1 (a modelling run).

## Enabling it

Add the step to `pipeline.ops` after `tss_compliance`, and add a `colav:` section to the ship model (cos-data
`config/vehicle/ship/*.yaml`):

```yaml
pipeline:
    ops     : [ tss_compliance, collision_avoidance.spmpc, stop_for_safety, overtaking_distance, apply_momentum ]
    postops : [ collision_avoidance, tss_lane ]
colav:
    range   : 2000
    d_safe  : 300
    d_close : 150
```

- `colav.enabled: false` disengages SB-MPC without touching the pipeline: the vessel follows her planned trip and the
  solver is never built. It defaults to `true`. It applies to every vessel that uses the ship model, so give own ship
  her own model file when the targets must not avoid.
- A model that lists the step without a `colav:` section fails to build.
- An unknown key in `colav:` fails to build.
- `colav.solver` names the solver class; another class can be swapped in without a code change. The name is a
  module path whose last part is both the file and the class (`a.b.MySolver` loads class `MySolver` from
  `a/b/MySolver.py`). The class takes the settings dict and provides `range`, `replan` and `get_optimal_control`.
- Every setting is covered by `tests/cos/behavior/control/test_SbmpcSettings.py`: accepted, read from the ship
  model, and shown to change a decision or cost.
- **No cos-data ship model has it enabled today.** The test runs add it to their run copies only.

## Settings (`colav:`)

| Key | Default | Meaning |
|---|---|---|
| `enabled` | true | `false` disengages the step; anything but `true` or `false` fails to build |
| `solver` | `cos.behavior.control.ScenarioBasedModelPredictiveControl` | Class loaded by the step |
| `range` | 2000 m | Targets considered |
| `horizon` | 120 s | Prediction length |
| `dt` | 5 s | Prediction step |
| `replan` | 5 s | Simulated seconds between plans |
| `d_safe` | 300 m | Risk threshold; collision cost below it |
| `d_close` | 150 m | Close quarters |
| `standon_time` | 60 s | A stand-on vessel acts once close quarters are this near |
| `headon_sector` | 13° | Head-on sector (Rule 14) |
| `offsets` | −90, −60, −45, −30, −15, 0, 15, 30, 45, 60, 90° | Candidate course offsets; positive is starboard; must include 0 |
| `factors` | 0, 0.5, 1 | Candidate speed factors; must include 1 |
| `w_coll`, `w_close`, `w_colregs`, `w_standon`, `w_chi`, `w_u`, `w_change` | 1000, 200, 50, 20, 1.5, 10, 5 | Cost weights |
| `land_check_every` | 1 | Prediction steps between land checks |
| `turn_dynamics` | true | Predict own ship's turns and speed changes with its rate of turn and momentum; false: instant |
| `overtaking` | true | Rule 13 roles (overtaking, being overtaken); false: no COLREG role, collision costs only |
| `head_on` | true | Rule 14 give-way role; false: no COLREG role |
| `give_way` | true | Rule 15 give-way role (crossing, target to starboard); false: no COLREG role |

The four switches take `true` or `false`; anything else is refused. A role switched off leaves the target with no
COLREG role: it is avoided on collision cost alone, with no side penalty and no stand-on. The overtaking role carries
no side penalty even when on, so `overtaking: false` changes only the vessel being overtaken, which no longer stands
on. Stand-on for a crosser from port (Rules 15, 17) has no switch.

## Features

**Prediction**
- Own ship: 33 candidates (11 offsets × 3 factors), all predicted at once with numpy.
- The turn rate and speed response come from the ship model, the same limits `apply_momentum` applies.
- Targets: constant velocity.

**Risk gate**
- A target is a risk if, on the nominal track, it comes within `d_safe` inside the horizon.
- With no risk, the vessel keeps its nominal command and nothing else is evaluated.

**COLREG roles (Rules 13–17)**

| Role | Geometry | What the solver does |
|---|---|---|
| Overtaking (Rule 13) | Own ship more than 22.5° abaft the target's beam, closing | Turns either side |
| Overtaken | Target abaft own ship's beam, closing | Stands on |
| Head-on (Rule 14) | Target within ±13° of own heading, courses reciprocal within ±13° | Gives way; turning to port costs extra |
| Crossing, target to starboard (Rule 15) | Any other bearing to starboard | Gives way; turning to port costs extra |
| Crossing, target to port (Rules 15, 17) | Any other bearing to port | Stands on |
| No role | Target slower than 0.1 m/s | Treated as a fixed obstacle |

- **Stand-on.** The vessel keeps course and speed until close quarters are less than `standon_time` away. Then it may
  act, but a port turn costs extra (Rule 17(c)).
- **Kept roles.** A target's role is fixed when its risk begins and kept while the risk lasts. This stops a vessel
  that has turned to starboard in a head-on from re-judging the target as a port crosser and turning back.

**Costs (lowest total wins)**
- **Collision:** closeness below `d_safe`, weighted by 1/time, so near-term conflicts count more.
- **Close quarters:** any approach under `d_close`, not discounted by time (the Rule 2(b) departure).
- **COLREG:** a port turn as give-way vessel or acting stand-on vessel; any manoeuvre while standing on.
- **Manoeuvre size:** course and speed changes.
- **Hysteresis:** change from the previous decision.

**Navigable water**
- A candidate whose track would put the vessel's box on land or into a no-entry zone is rejected.
- If every candidate is rejected, the vessel stops (offset 0, factor 0).
- A vessel already inside a no-entry zone is checked against land only, so a route through such a zone does not stop
  her.

**Intents (Rule 8)**
- `Manouever.CollisionAvoidance.CourseAlteration` while an offset is held.
- `Manouever.CollisionAvoidance.Decelerate` while the factor is below 1.

**Cost:** about 0.3 ms per plan with 1 target and 0.6 ms with 20. No measurable change in run time.

## Limitations (by design, or not yet built)

- **Rule 18 precedence is not implemented.** Vessels not under command, restricted in their ability to manoeuvre, or
  engaged in fishing get no priority (SBMPC.SPEC R06c, R06d). This is why fishing vessels are excluded.
- **Rule 18(c) and 18(d)** ("so far as possible", "avoid impeding"): not modelled (`bugs/SBMPC.001.md`).
- **Rules 9, 10 and 19:** no narrow-channel, traffic-separation-lane or restricted-visibility behaviour. SB-MPC may
  steer out of a lane.
- **Targets are predicted at constant velocity.** No uncertainty and no anticipation of a target's own manoeuvre.
- **Both vessels may run SB-MPC.** Neither assumes the other will act, and this case has not been tested.
- **Land is checked only at prediction steps** (every 5 s × `land_check_every`). A thin strip between steps can be
  missed.
- **Depth is not considered.** Only land and no-entry zones block a candidate.
- **A target without a key** (not a vessel object) is re-judged on every plan; its role is never kept.
- **The prediction ignores the path ahead.** It runs the nominal course straight for 120 s, so near a turn or a berth
  the nominal track can look blocked by land.
- **Not covered by tests.** There are no unit or pipeline tests yet; the test plan lists them.

## Known bugs

From the first COS runs (Trondheim, Singapore) and code review. Each will get a test before it is fixed.

| # | Bug | Effect | Seen |
|---|---|---|---|
| B1 | No passing-side preference in a head-on: only port turns are penalised | Give-way vessels pass starboard-to-starboard when the distance looks acceptable; Rule 14.a findings 8 → 25 | Singapore |
| B2 | Give-way acts late: the collision cost is discounted by time, so a risk a minute away costs less than a turn | Risk and give-way role held for 30 s or more with no manoeuvre; one pass at 73 m | Singapore, Trondheim |
| B3 | Targets are gated by distance (`range`), not time to closest approach | Fast targets are picked up 10–20 s before closest approach, or not at all (2.1 km at 30 m/s ignored) | Trondheim, probe |
| B4 | A kept role is cleared after one plan without risk | Role flips mid-encounter (overtaking → stand-on) | Trondheim |
| B5 | Decisions flip side at high speed | Up to 9 offset sign changes per vessel in 20 min | Singapore (60 m/s vessels) |
| B6 | `d_safe` does not match the rule engine's distances | No action on a 642 m pass the rules still judged a Rule 14.a breach | Trondheim |
| B7 | Collision cost takes the worst target only (`max`, not sum) | Passing close to two vessels costs the same as passing close to one | Code review |
| B8 | Prediction is optimistic in large turns: `apply_momentum` blends velocity vectors and loses speed, the prediction does not | Turns of 60–90° cover less ground than predicted | Code review |
| B9 | `SBMPC.SPEC` marks unbuilt work as done (R06c, R06d, tests, cos-data config) | The spec overstates the state of the code | Review, 4 Dec |

Not SB-MPC bugs, but they affect its tests:
- Scenario speeds were up to 39 times the vessels' service speed. Fixed on 2026-12-04: stored speeds are now at
  most 3 times (`shiprepair/speedcap.py`). SB-MPC runs only at `PACE=1` and is off in faster modelling runs.
  The first run results above predate the fix.
- Two Singapore vessels (IMO 9129304, 9292876) start overlapping.
- Random-walk vessels and swarms are unseeded, so runs are not reproducible.
