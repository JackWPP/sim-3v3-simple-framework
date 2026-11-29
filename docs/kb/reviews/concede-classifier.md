# Automatic concede-goal classifier (round 39)

Pre-registered taxonomy (see `concede-taxonomy.md`):
- **A** own-restart lost: last set play before the goal was **ours** and within `--window` (default 25 s);
- **B** their-restart: last set play was **theirs** within the window;
- **C** open play / scramble: no set play within the window.

Tool: `tools/concede_classifier.py --dir /tmp/official [--match <uuid-prefix>] [--window 25] [--json out.json]`
It reads the archived replay manifests (events), auto-detects our side from actor team names (`Robot`),
prints per goal: time, category, last setup type/side, dt, and touch counts (ours/theirs in window).

## Validation on the 4 SWISS matches (v4.5b era)

| match | side | conceded | goals (time -> cat) |
|---|---|---|---|
| 890adfc4 (0:1 aqqqq) | away | 1 | 321.3 **A** (our goal kick 15.3 s before) |
| 79ed9bb6 (0:3 lyrics) | away | 3 | 88.4 **B** (their throw-in 17.0 s), 146.1 **C** (setup 74.7 s ago), 724.9 **B** (their throw-in 19.3 s) |
| 9f2616b3 (0:2 林) | away | 2 | 203.5 **A** (our goal kick 22.9 s), 711.6 **B** (their throw-in 15.8 s) |
| 1cdb70c3 (2:1 win) | home | 1 | 653.7 **C** (their throw-in 193.6 s ago) |

**SWISS-only total: 7 conceded -> A=2 (29%), B=3 (43%), C=2 (29%).**

(The 1:10 QUALIFY vs AI is reported separately: 10 conceded, all C, opponent strength outlier — not used for taxonomy decisions.)

Classifier output equals the manual frame-level labels for every goal (the earlier manual count of "6" missed 79ed9bb6's 146.1 s goal; the 7-goal count is correct).

## How it feeds the loop

- Every future `official_round_watch.py` archive can be run with `--match <uuid>` to label that match's concessions in seconds;
- Decision rule (pre-registered): after the 11:00 match, if `A>=1` -> ship **v4.7** (space-kick); if `A==0 and B>=1` -> ship **v4.11** (counterpress); if all C -> keep v4.6 and study open play.
- `--json` output is stable for dashboards/trends (per match: side, goals[] with cat/setup/dt/touches).

## Wired into the auto pipeline (round 40)

`tools/official_round_watch.py::_run_review()` now, for every new official match, appends to
`docs/kb/reviews/round-<uuid8>.md`:

1. `eval_candidate` (single-match KEEP/ITERATE/ROLLBACK vs baseline era);
2. `decision_audit` (decision-level failure rates);
3. `concede classifier` (A/B/C per conceded goal, JSON to `/tmp/concede-<uuid8>.json`);
4. `decide_next_version` (pre-registered recommendation: v4.7 if A>=1, v4.11 if A==0 and B>=1, else keep v4.6, with the exact `ship_now.py` command).

Verified by re-running `_run_review()` on the archived 9f2616b3 (A=1,B=1 -> recommends v4.7 with ship command).
So after the 11:00 match the watcher alone produces the full post-match packet, including which candidate to ship.
