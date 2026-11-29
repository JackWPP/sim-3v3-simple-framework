#!/usr/bin/env python3
"""Offline tests for the v4.17-clean controlled-kick decisions (no ROS/sim).

Covers `_coordinated_kick_plan()` on the shipped v4.6 base:
- shoot only inside ~3.5m of the opponent goal (shot-quality audit: 0/11 on
  target from >=3m, median shot distance 7.6m);
- longer-range balls are progress pushes (soft power 3.8-4.6) instead of
  goal-aimed long kicks;
- own-third clear now targets the forward flank, not the midfield (out-cost
  audit: 29% of own-third touches let the opponent into our third within 12s).

Run: python3 tools/kick_plan_tests.py   (exit 0 = all pass)
"""
from __future__ import annotations

import math
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_fw = types.ModuleType("booster_agent_framework")


class _AgentBase:
    def __init__(self, *_a, **_k):
        pass


class _AgentFeatures:
    def __init__(self, *_a, **_k):
        pass


_fw.AgentBase = _AgentBase
_fw.AgentFeatures = _AgentFeatures
sys.modules.setdefault("booster_agent_framework", _fw)

from src.framework.types import (  # noqa: E402
    ADULT_FIELD_DIMENSIONS,
    BallState,
    Context,
    Pose2D,
    RobotState,
)
from src.player import Player  # noqa: E402
from src.param import (  # noqa: E402
    FRONT_PUSH_POWER,
    KICK_POWER_CLEAR,
    KICK_POWER_DRIBBLE,
    RETENTION_KICK_POWER_MAX,
)

OUR_TEAM = 1


class FakeBackend:
    def __init__(self, mode: str = "walk") -> None:
        self.mode = mode
        self.velocities: list[tuple[float, float, float]] = []
        self.kicks: list[tuple[float, float]] = []

    def set_velocity(self, vx: float, vy: float, vyaw: float) -> None:
        self.velocities.append((vx, vy, vyaw))

    def kick(self, direction: float, power: float, ball_x: float, ball_y: float) -> None:
        self.kicks.append((direction, power))

    def release_kick(self) -> None:
        pass

    def request_mode(self, mode: str) -> None:
        self.mode = mode

    def get_up(self) -> None:
        pass


def make_player(pid: int, pose: tuple[float, float], backend: FakeBackend) -> Player:
    p = Player(pid, SimpleNamespace(team_id=OUR_TEAM), backend)
    return p


def make_context(
    *,
    now: float = 10.0,
    ball: tuple[float, float] | None = (0.0, 0.0),
    teammates: dict[int, tuple[float, float]] | None = None,
    opponents: dict[int, tuple[float, float]] | None = None,
) -> Context:
    tm = {pid: RobotState(player_id=pid, pose=Pose2D(x=x, y=y))
          for pid, (x, y) in (teammates or {}).items()}
    om = {pid: RobotState(player_id=pid, pose=Pose2D(x=x, y=y))
          for pid, (x, y) in (opponents or {}).items()}
    return Context(
        now=now,
        dt=1.0 / 30.0,
        team_id=OUR_TEAM,
        field=ADULT_FIELD_DIMENSIONS,
        game=None,
        ball=BallState(x=ball[0], y=ball[1]) if ball else None,
        teammates=tm,
        opponents=om,
    )


BACKEND = FakeBackend()


def plan(ball: tuple[float, float], *, opponents=None, teammates=None):
    poses = {1: (ball[0] - 0.3, ball[1]), 2: (-5.0, 2.0), 3: (0.0, -3.0)}
    p = make_player(1, poses[1], BACKEND)
    ctx = make_context(ball=ball, teammates=poses, opponents=opponents)
    p.context = ctx
    p.action = ""
    out = p._coordinated_kick_plan()
    assert out is not None, f"plan None for ball={ball}"
    direction, power = out
    return p.action, direction, power


def test_shot_only_close() -> None:
    """Ball 4.0m out, goal at ~+7.25 -> 3.25m <= 3.5m: must shoot."""
    action, direction, power = plan((4.0, 0.0))
    assert action in ("attack:front_shoot", "attack:shoot"), action
    assert 0.0 <= abs(direction) <= math.pi / 2, direction
    assert power >= 5.0, power


def test_no_long_shot() -> None:
    """Ball at midfield (goal ~7.25m away): controlled push, not a goal-aimed shot."""
    action, direction, power = plan((0.0, 0.0))
    assert action in ("attack:retain", "attack:progress"), action
    assert power <= max(KICK_POWER_DRIBBLE, RETENTION_KICK_POWER_MAX) + 1e-6, power
    assert math.cos(direction) > 0.3, "controlled push must go forward"


def test_retain_avoids_blocked_lane() -> None:
    """Three opponents wall the direct lane: retention must pick a lateral outlet."""
    action, direction, power = plan(
        (-1.0, 0.0),
        opponents={7: (1.0, 0.0), 8: (1.4, 1.4), 9: (1.4, -1.4)},
    )
    assert action == "attack:retain", action
    assert abs(math.sin(direction)) > 0.2, f"should go lateral, dir={direction:.2f}"
    assert RETENTION_KICK_POWER_MAX - 1e-6 <= 4.6


def test_retain_never_reverses() -> None:
    """Retention landing point must stay ahead of the ball (no own-goal passes)."""
    action, direction, power = plan((-2.0, 2.0), opponents={7: (0.0, 1.5)})
    assert action == "attack:retain", action
    assert math.cos(direction) > 0.2, direction
    assert 3.2 - 1e-6 <= power <= 4.6 + 1e-6, power


def test_front_push_is_soft() -> None:
    """Front-third static ball 6.5m out: soft push (<=4.6) instead of FRONT_SHOT_POWER.""",
    action, direction, power = plan((1.0, 2.0))
    assert action == "attack:front_push", action
    assert power <= FRONT_PUSH_POWER + 1e-6, power
    assert math.cos(direction) > 0.3, "front push must go forward"


def test_own_third_clear_forward_flank() -> None:
    """Own-third ball: clear towards the forward flank, never straight ahead to (0,0)."""
    action, direction, power = plan((-4.0, 1.0))
    assert action == "attack:own_third_clear", action
    assert math.cos(direction) > 0.5, "clear must go forward"
    assert math.sin(direction) > 0.0, "ball on +y side -> clear towards +y flank"
    assert abs(power - KICK_POWER_CLEAR) < 1e-6, power


def test_midfield_press_clear_forward() -> None:
    """Own half, opponent within 1.4m: clear forward to the flank."""
    action, direction, power = plan((-1.5, 1.0), opponents={7: (-1.2, 1.2)})
    assert action == "attack:clear", action
    assert math.cos(direction) > 0.3, direction


def main() -> int:
    tests = [
        ("test_shot_only_close", test_shot_only_close),
        ("test_no_long_shot", test_no_long_shot),
        ("test_retain_avoids_blocked_lane", test_retain_avoids_blocked_lane),
        ("test_retain_never_reverses", test_retain_never_reverses),
        ("test_front_push_is_soft", test_front_push_is_soft),
        ("test_own_third_clear_forward_flank", test_own_third_clear_forward_flank),
        ("test_midfield_press_clear_forward", test_midfield_press_clear_forward),
    ]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"ERROR {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
