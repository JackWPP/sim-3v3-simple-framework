# v4.11 counterpress (candidate, NOT shipped)

Base: shipped v4.6 behaviour (`6f6a421` code path; emergency-kick variant removed on this branch so it is a *single-mechanism* change).
Package: `build/candidates/v411-counterpress.agent`, 863779 B, sha256 `a198fb82db4c306943877169ff9a0338753307cd09ba5374c4ee14520f679624`.

## Why (evidence)

Official SWISS conceded-goal taxonomy (`concede-taxonomy.md`): 6 goals -> 2 own-restart (A, 33%), 3 open-play (B, 50%), 1 scramble (C, 17%). v4.6's set-play pass-clearance targets A; nothing targets B (transition defence). v5.0's Lever C counter-press is the single mechanism for B (top playbook: recover within 2 s).

## Mechanism

- `_update_touch_events()`: one-frame ball-speed jump > 1.5 m/s counts as one touch; the side is ours if our nearest robot <= 0.75 m. Own -> opponent touch sets `store.loss_t` (loss timestamp).
- In `_act_normal`, within `PRESS_DURATION_S=2.0 s` of a loss (and ball in our half / not opponent third, PLAYING, not stopped, no set play, no out-of-bounds retreater):
  - P1 = nearest field player: within 0.55 m -> `press:clear` (kick towards our flank, power 5.0); else `press:first` omni 1.8 m/s at the ball;
  - P2 = second nearest: `press:block` at ball + 1.2 m towards own goal, 1.8 m/s;
  - P3 = third (only if ball in our half): `press:lane` at goal-side 2.5 m, 1.6 m/s;
  - keeper keeps `guard()` (labelled `press:keeper`).
- Params: `PRESS_TOUCH_DETECT_DV`, `PRESS_TOUCH_NEAR_M`, `PRESS_ON_LOSS_WINDOW_S`, `PRESS_MAX_LOSS_BALL_X`, `PRESS_FIRST_SPEED/CONTACT_M/POWER`, `PRESS_BLOCK_D/SPEED`, `PRESS_LANE_D/SPEED`, `PRESS_LANE_MAX_BALL_X`, `PRESS_DURATION_S` (all in `src/param.py`).

## Offline verification

- `tools/decision_tests.py`: **10/10 PASS**, including new
  - `test_touch_detection_marks_loss` (own touch -> opponent touch sets `loss_t`);
  - `test_press_window_assigns_roles` (P1 press, P2 block, keeper keeps goal);
  - `test_press_skipped_when_not_playing` (stopped / set play never presses).
- `replay_playcheck` on 4 official SWISS replays (correct `--our-side`): `890adfc4` 6212 frames, `79ed9bb6` 6721, `9f2616b3` 6897, `1cdb70c3` 6632 -> **4/4 PASS, 0 exceptions** (freeze windows 0/0/3/1 are historical stuck-ball frames, not strategy exceptions).
- Instrumented run (temp copy of the tree, `1cdb70c3`): 15 loss events detected, press window hit 21 frames (P1/P2/P3 all assigned). This proves the branch activates on real losses.
- Known caveat: replay traces contain historical robot positions, so this validates *no exceptions* and *branch reachability*, not the effect of faster pressing.

## Ship rule (pre-registered)

Ship only if the next official match shows B-class (open-play) concessions dominate AND v4.6 has no discipline regression, i.e.:
1. after the 11:00 match, `round-<uuid>.md` (auto review) / `concede-taxonomy` shows open-play concessions (B) >= 2 or v4.6's A-class fix visibly worked; and
2. ship order stays `v4.7` (if A-class persists) > `v4.11` (if B-class dominates) > `v5.0-final2`;
3. after shipping, 2 official matches decide: KEEP if penalties <=1/match and goals conceded <=1.5/match; ROLLBACK if >=2 strategy penalties in one match or >=4 conceded.

Default on platform remains v4.6 (version 50). This package is not uploaded.
