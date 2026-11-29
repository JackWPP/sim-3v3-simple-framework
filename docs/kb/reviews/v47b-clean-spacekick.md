# v4.7b (clean single-mechanism candidate) — space-kick first touch

## Why a rebuild

`build/candidates/v47-spacekick.agent` (863658 B, sha `69080d4a…`) inspects to contain
`space_kick` **and** `setplay:emergency_kick` — i.e. it was built on the v4.6b (emergency)
tree, so shipping it would introduce two mechanisms at once. Per the single-mechanism
rule it is retired as a ship candidate.

## What v4.7b is

Base = shipped v4.6 (`build/v46-final.agent`, sha `a40ae045…`, v4.6 behaviour: no
`force_kick`, no `emergency_kick`, no counterpress) + exactly one mechanism:
己方三区定位球「找空间」第一脚.

- `src/main.py::_space_kick_target(context, ball)`: candidates r ∈ {2.5, 4.0, 5.5} m,
  θ ∈ ±100° (20° step, relative to ball→opponent-goal), clamp in-field with 1.0 m
  margins; score = min opponent distance **along the whole kick lane** (samples
  40/70/100%) capped at 6 m + 0.12·x (forward bias).
- `_set_play_kick_plan` fallback: `elif ball.x < -3.5 and _space_kick_target(...)` —
  replaces the blind "forward 2 m" push only in our own third; all other branches
  (corner/free-kick/penalty/mate pass/lateral push/touchline push) unchanged.
- `src/param.py`: `SET_PLAY_SPACE_MARGIN_M=1.0`, `SET_PLAY_SPACE_MIN_OPP_CLEAR_M=2.4`,
  `SET_PLAY_SPACE_RADII_M=(2.5,4.0,5.5)`, `SET_PLAY_SPACE_ANGLE_DEG=100`,
  `SET_PLAY_SPACE_ANGLE_STEP_DEG=20`, `SET_PLAY_SPACE_POWER_BASE=3.2`,
  `SET_PLAY_SPACE_POWER_PER_M=0.45`, `SET_PLAY_SPACE_POWER_MAX=6.0`.

## Evidence for the mechanism

4 official SWISS replays, 53 of our restarts: landings within <1.5 m of an opponent
retained the second ball only 20% (3/15); landings ≥3.0 m away retained 75% (9/12);
forward-only pushes 36.7% (11/30) vs lateral/backward 78.3% (18/23). Lane-clearance
scoring fixes the naive "empty endpoint but 1.1 m past a defender" line: in the same
scenario the chosen lane clearance goes 1.10 m → 1.93 m (endpoint 4.4 m wide).

## Gates (all green on this tree)

- `py_compile` OK; `tools/check_names.py` CHECK_OK; `tools/static_check.py` STATIC_CHECK_OK.
- `tools/decision_tests.py`: **9/9 PASS** including
  `test_space_kick_prefers_clear_lane` (lane ≥2.4 m, not toward our goal line) and
  `test_space_kick_never_backwards_into_box`.
- `tools/replay_playcheck.py`: 890adfc4(away) / 79ed9bb6(away) / 9f2616b3(away) /
  1cdb70c3(home) → **4/4 PASS, 0 exceptions**.
- Package: `build/candidates/v47b-spacekick.agent`, **863032 B**, sha256
  `dd1937eec688365f9a43506880320e65a2e4ddd303b15771c10cff230e6d411e`;
  unzip markers: `space_kick`/`_space_kick_target` present, no `emergency_kick`,
  no `force_kick`, no `press:*`.

## Ship condition (pre-registered)

Ship v4.7b only if the post-round concede classification has **A ≥ 1** (own-restart
concessions). After shipping, judge over ≥2 official matches: keep if own-restart
concessions = 0 and restart-retention ≥55%; roll back to v4.6 on any single match with
≥4 conceded or ≥2 strategy penalties.

## Offline evaluation on real restart layouts (round 42)

`tools/spacekick_offline_eval.py` reconstructs every own-third official restart from the
archived replays (opponent layout at the placement-complete frame, ball in team view) and
compares the v4.6 fallback versus v4.7b on the **whole-lane clearance** metric:

- n = 27 own-third restarts (goal kicks / throw-ins / corners) across the archived official
  matches; v4.6 median lane clearance **1.92 m** → v4.7b **3.23 m**;
- 12 of the 17 blocked restarts (v4.6 lane < 2.4 m) become clear (≥2.4 m) with v4.7b;
- 5 remain blocked (no safe lane exists with 3 opponents around);
- 0 restarts become newly blocked (the 3 "worse by >0.3 m" cases already had 6.0–7.8 m
  clearance, i.e. no functional regression).

Report: `docs/kb/reviews/spacekick-offline-eval.md`.

## Validation caveat discovered in round 43 (important)

`tools/replay_playcheck.py` on the archived official matches replays our strategy against
**historical robot poses**.  Instrumenting `_set_play_kick_plan` shows it is **never called**
on those archives (our pre-v4.6 set-play approach put the taker outside the 2.2 m kick
radius at the replayed frames), so:
- the 4/4 replay gates prove "no crash / no freeze", **not** that this mechanism fires;
- the complete-replay kick traces of v4.6 vs v4.7b are byte-identical (1859 kick lines each,
  0 diffs), i.e. the mechanism's blast radius cannot be measured from replays.

What we use instead for the decision layer (all green):
- synthetic branch tests in `tools/decision_tests.py` (now **11/11 PASS**):
  `test_set_play_uses_spacekick_when_no_mate` (own-third goal kick with no safe mate ->
  chosen lane clearance >= 2.4 m, power 3.2–6.0) and
  `test_set_play_prefers_safe_mate_pass` (when a safe mate exists, `_space_kick_target`
  must **not** be called - sentinel assertion - and the pass still goes forward);
- geometry evaluation over the 27 real own-third restart layouts (previous section).

Ship decision still uses the official-match outcome: A-class concessions go to zero and
restart retention >= 55% over >= 2 matches -> keep; roll back on >= 4 conceded or >= 2
strategy penalties in any single match.
