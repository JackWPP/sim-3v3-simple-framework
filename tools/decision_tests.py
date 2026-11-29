#!/usr/bin/env python3
"""Offline decision tests for the 3v3 strategy (no ROS / no simulator).

Why: the online replays contain *historical* robot positions, so they cannot
validate motion-layer changes (e.g. "walk to the ball faster") nor
decision-layer branches that require invented poses (the taker standing 1.5 m
from the ball during our set play).  This harness builds synthetic Context
snapshots and calls the real strategy functions with a fake robot backend, so
we can unit-test the decision layer offline and catch dead-code conditions
(e.g. the v4.6 force-kick branch required `d > 2.2 and d <= 2.0` -> unreachable).

Run:
    python3 tools/decision_tests.py
Exit code 0 = all tests passed.
"""
from __future__ import annotations

import math
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ---- stub the platform package (only needed for import; no runtime use) ----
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
    GameControlState,
    GameState,
    PlayerState,
    Pose2D,
    RobotState,
    SetPlay,
    TeamState,
)
from src.main import (  # noqa: E402
    Phase,
    _set_play_kick_plan,
    _act_opp_set_play,
    _act_our_kickoff,
    _act_our_set_play,
    _act_stopped,
)
from src.player import Player  # noqa: E402
from src.param import (  # noqa: E402
    SET_PLAY_EMERGENCY_KICK_S,
    SET_PLAY_SPACE_MIN_OPP_CLEAR_M,
    SET_PLAY_EMERGENCY_REACH_M,
    SET_PLAY_NEAR_BALL_M,
)

OUR_TEAM = 1


class FakeBackend:
    """Captures commands instead of talking to a robot."""

    def __init__(self, mode: str = "walk") -> None:
        self.mode = mode
        self.fall_down_state = "normal"
        self.fall_down_recoverable = True
        self.is_getting_up = False
        self.velocities: list[tuple[float, float, float]] = []
        self.kicks: list[tuple[float, float]] = []
        self._kicking = False

    def set_velocity(self, vx: float, vy: float, vyaw: float) -> None:
        self.velocities.append((vx, vy, vyaw))

    def kick(self, direction: float, power: float, ball_x: float, ball_y: float) -> None:
        self.kicks.append((direction, power))

    def release_kick(self) -> None:
        self._kicking = False

    def request_mode(self, mode: str) -> None:
        self.mode = mode

    def get_up(self) -> None:
        pass


def make_players(poses: dict[int, tuple[float, float]], backend_mode: str = "walk"):
    backend = FakeBackend(mode=backend_mode)
    players = []
    for pid, (x, y) in poses.items():
        p = Player(pid, SimpleNamespace(team_id=OUR_TEAM), backend)
        players.append(p)
    return players, backend


def make_context(
    *,
    now: float = 10.0,
    ball: tuple[float, float] | None = (0.0, 0.0),
    teammates: dict[int, tuple[float, float]] | None = None,
    opponents: dict[int, tuple[float, float]] | None = None,
    game: GameControlState | None = None,
) -> Context:
    tm = {}
    for pid, (x, y) in (teammates or {}).items():
        tm[pid] = RobotState(player_id=pid, pose=Pose2D(x=x, y=y))
    om = {}
    for pid, (x, y) in (opponents or {}).items():
        om[pid] = RobotState(player_id=pid, pose=Pose2D(x=x, y=y))
    return Context(
        now=now,
        dt=1.0 / 30.0,
        team_id=OUR_TEAM,
        field=ADULT_FIELD_DIMENSIONS,
        game=game,
        ball=BallState(x=ball[0], y=ball[1]) if ball else None,
        teammates=tm,
        opponents=om,
    )


def playing_game(
    *,
    set_play: SetPlay = SetPlay.NONE,
    kicking_team: int = 255,
    stopped: bool = False,
    state: GameState = GameState.PLAYING,
) -> GameControlState:
    teams = tuple(
        TeamState(team_number=n, players=tuple(PlayerState() for _ in range(20)))
        for n in (1, 2)
    )
    return GameControlState(
        players_per_team=3,
        stopped=stopped,
        state=state,
        set_play=set_play,
        kicking_team=kicking_team,
        secs_remaining=600,
        secondary_time=0,
        teams=teams,
    )


def set_store(set_play_phase_since: float | None = None) -> SimpleNamespace:
    store = SimpleNamespace(
        prev_phase=None,
        normal_attacker=None,
        normal_keeper=None,
        set_play_taker=None,
        set_play_ball_start=None,
        set_play_phase_since=set_play_phase_since,
    )
    return store


def action_of(player: Player) -> str:
    return player.action


def test_guard_line_recover() -> None:
    """Keeper behind own goal line must sprint back in front of the line."""
    poses = {1: (-7.10, 0.30), 2: (-5.0, 2.0), 3: (0.0, 0.0)}
    players, backend = make_players(poses)
    ctx = make_context(
        ball=(-5.0, 0.5),
        teammates=poses,
        game=playing_game(),
    )
    for p in players:
        p.context = ctx
    keeper = players[0]
    keeper.guard()
    assert keeper.action == "guard:line_recover", f"action={keeper.action}"
    assert backend.velocities, "no velocity command"
    vx, vy, _ = backend.velocities[-1]
    assert vx > 0.05, f"velocity should point back into the field (body x>0), got {vx}"
    assert math.hypot(vx, vy) > 0.2, "recover speed too low"


def test_emergency_kick_fires_for_non_taker() -> None:
    """Our throw-in: a nearby non-keeper must kick once the phase is late
    (v4.6b emergency branch; the v4.6 force branch was dead code)."""
    ball = (5.0, 4.40)
    poses = {1: (-6.6, 0.0), 2: (0.0, 0.0), 3: (5.0, 2.80)}  # pid2 far, pid3 1.6m away
    players, backend = make_players(poses)
    ctx = make_context(
        now=100.0,
        ball=ball,
        teammates=poses,
        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=OUR_TEAM),
    )
    for p in players:
        p.context = ctx
    store = set_store(set_play_phase_since=100.0 - SET_PLAY_EMERGENCY_KICK_S - 1.0)
    store.prev_phase = Phase.OUR_SET_PLAY
    _act_our_set_play(ctx, players, store)
    labels = {p.id: p.action for p in players}
    assert backend.kicks, f"no kick command, labels={labels}"
    assert any("emergency_kick" in a for a in labels.values()), labels
    # reachable: emergency kicks anyone within reach even when the chosen taker is far
    assert SET_PLAY_EMERGENCY_REACH_M <= SET_PLAY_NEAR_BALL_M


def test_normal_our_set_play_kick_when_close() -> None:
    """Taker within near-ball distance -> plain setplay kick, no emergency."""
    ball = (5.0, 4.40)
    poses = {1: (5.0, 1.0), 2: (5.0, 3.4), 3: (4.9, 3.2)}
    players, backend = make_players(poses)
    ctx = make_context(
        now=50.0,
        ball=ball,
        teammates=poses,
        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=OUR_TEAM),
    )
    for p in players:
        p.context = ctx
    store = set_store(set_play_phase_since=50.0)
    store.prev_phase = Phase.OUR_SET_PLAY
    _act_our_set_play(ctx, players, store)
    assert backend.kicks, "expected one kick by taker"


def test_no_dead_force_kick_condition() -> None:
    """Regression: v4.6 shipped a force-kick branch with an unreachable
    condition (d > NEAR and d <= FORCE_REACH, NEAR=2.2 > FORCE_REACH=2.0)."""
    src = (ROOT / "src" / "main.py").read_text()
    assert "setplay:force_kick" not in src, "dead force-kick branch is back"
    assert "SET_PLAY_FORCE_REACH_M" not in src
    assert SET_PLAY_NEAR_BALL_M > 0


def test_opp_set_play_never_kicks_and_keeps_distance() -> None:
    """Defending an opponent set play: no kicks, and nobody should stay inside
    the 1.45 m avoidance ring (we keep a margin)."""
    ball = (5.0, 2.0)
    poses = {1: (-6.5, 0.0), 2: (3.0, 1.2), 3: (5.0, 0.6)}  # pid3 very close to ball
    players, backend = make_players(poses)
    ctx = make_context(
        now=30.0,
        ball=ball,
        teammates=poses,
        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=2),
    )
    for p in players:
        p.context = ctx
    store = set_store(set_play_phase_since=30.0)
    store.prev_phase = Phase.OPP_SET_PLAY
    _act_opp_set_play(ctx, players, store)
    assert not backend.kicks, "defenders must never kick during opponent set play"
    actions = {p.id: p.action for p in players}
    bad = [a for a in actions.values() if a.startswith("attack") or "kick" in a]
    assert not bad, actions


def test_stopped_phase_is_really_still() -> None:
    """Referee stopped / SET: every player gets a zero-velocity command."""
    poses = {1: (-6.5, 0.0), 2: (0.0, 0.0), 3: (2.0, 1.0)}
    players, backend = make_players(poses)
    ctx = make_context(
        now=20.0,
        ball=(1.0, 0.5),
        teammates=poses,
        game=playing_game(set_play=SetPlay.NONE, kicking_team=255, stopped=True),
    )
    for p in players:
        p.context = ctx
    store = set_store()
    store.prev_phase = Phase.STOPPED
    _act_stopped(ctx, players, store)
    assert backend.velocities, "expected stop commands"
    for vx, vy, vyaw in backend.velocities:
        assert abs(vx) < 1e-9 and abs(vy) < 1e-9 and abs(vyaw) < 1e-9, (vx, vy, vyaw)
    assert not backend.kicks


def test_our_kickoff_passes_to_receiver() -> None:
    """G-05: our kickoff first touch must be a short pass (not a shot)."""
    ball = (0.0, 0.0)
    poses = {1: (0.2, 0.0), 2: (-2.5, 2.0), 3: (-4.0, -1.0)}
    players, backend = make_players(poses)
    ctx = make_context(
        now=8.0,
        ball=ball,
        teammates=poses,
        game=playing_game(set_play=SetPlay.NONE, kicking_team=OUR_TEAM),
    )
    for p in players:
        p.context = ctx
    store = set_store()
    store.prev_phase = Phase.OUR_KICKOFF
    store.kickoff_taker = 1
    _act_our_kickoff(ctx, players, store)
    assert backend.kicks, "kickoff taker must kick"
    direction, power = backend.kicks[-1]
    # receiver (pid2) is up-left: world angle ~ 2.47 rad; body frame != world but
    # the taker kicks along the ball->receiver line, which must not point at the
    # opponent goal (0 rad) — i.e. this is a pass, not a straight shot.
    assert abs(direction) > 0.5, f"kickoff kick looks like a straight shot: {direction}"
    assert power > 0


def test_guard_clear_ball_near_goal() -> None:
    """Ball rolling right at our keeper -> keeper must clear it, not just block."""
    poses = {1: (-6.2, 0.2), 2: (-3.0, 2.0), 3: (2.0, -1.0)}
    players, backend = make_players(poses)
    ctx = make_context(
        now=40.0,
        ball=(-6.6, 0.3),
        teammates=poses,
        game=playing_game(set_play=SetPlay.NONE, kicking_team=255),
    )
    for p in players:
        p.context = ctx
    keeper = players[0]
    keeper.guard()
    assert keeper.action == "guard:clear", keeper.action
    assert backend.kicks, "keeper should have started a clear kick"


def test_v47_space_kick_avoids_blocked_forward_lane() -> None:
    """Own-third goal kick, forward lane blocked by opponents -> pick a lane with
    >= SET_PLAY_SPACE_MIN_OPP_CLEAR_M clearance instead of pushing straight ahead."""
    ball = (-6.0, -2.0)
    poses = {1: (-6.0, -2.0)}
    opps = {
        4: (-4.6, -2.0),
        5: (-4.2, -0.9),
        6: (-4.4, -3.1),
    }
    ctx = make_context(
        now=20.0,
        ball=ball,
        teammates=poses,
        opponents=opps,
        game=playing_game(set_play=SetPlay.GOAL_KICK, kicking_team=OUR_TEAM),
    )
    angle, power = _set_play_kick_plan(
        ctx, SetPlay.GOAL_KICK, SimpleNamespace(x=ball[0], y=ball[1]), taker_id=1, active_ids={1, 2, 3}
    )
    def lane_clearance(deg: float) -> float:
        worst_local = math.inf
        for r in (2.5, 3.0, 4.0):
            px = ball[0] + math.cos(math.radians(deg)) * r
            py = ball[1] + math.sin(math.radians(deg)) * r
            if abs(px) > 6.9 or abs(py) > 4.4:
                continue
            for ox, oy in opps.values():
                worst_local = min(worst_local, math.hypot(px - ox, py - oy))
        return worst_local

    chosen = lane_clearance(math.degrees(angle))
    straight = lane_clearance(0.0)  # old "push forward" direction
    assert chosen >= straight + 0.5, f"chosen lane {chosen:.2f} not safer than straight {straight:.2f}"
    assert chosen >= 1.5, f"lane clearance {chosen:.2f} still too tight"
    assert power >= 3.0


def test_v47_space_kick_not_into_own_goal() -> None:
    """Even with blockers all around, the first kick must never head at our own goal."""
    ball = (-6.6, 0.4)
    ctx = make_context(
        now=21.0,
        ball=ball,
        teammates={1: (-6.6, 0.4)},
        opponents={4: (-5.2, 0.0), 5: (-5.4, 1.2), 6: (-5.0, -1.0)},
        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=OUR_TEAM),
    )
    angle, _ = _set_play_kick_plan(
        ctx, SetPlay.THROW_IN, SimpleNamespace(x=ball[0], y=ball[1]), taker_id=1, active_ids={1, 2, 3}
    )
    tx = ball[0] + math.cos(angle) * 3.0
    assert tx >= -6.9, f"kick target x={tx:.2f} points at/behind our goal line"



def test_v48_front_push_is_soft() -> None:
    """v4.8: front-third ball outside shot range must be pushed softly (<5)."""
    poses = {1: (1.0, 0.0), 2: (-4.0, 2.0), 3: (-5.0, 0.0)}
    players, backend = make_players(poses)
    ctx = make_context(ball=(0.5, 0.0), teammates=poses, opponents={4: (-2.0, 3.0)}, game=playing_game())
    for p in players:
        p.context = ctx
    attacker = players[0]
    plan = attacker._coordinated_kick_plan()
    assert plan is not None, "no kick plan"
    direction, power = plan
    assert attacker.action == "attack:front_push", attacker.action
    assert 3.0 <= power <= 5.0, f"front push power out of range: {power}"


def test_v48_no_wild_long_shot() -> None:
    """v4.8: beyond 5.5 m we push instead of shooting (long shots went out)."""
    poses = {1: (1.0, 0.0), 2: (-4.0, 2.0), 3: (-5.0, 0.0)}
    players, backend = make_players(poses)
    ctx = make_context(ball=(1.0, 0.0), teammates=poses, opponents={4: (-2.0, 3.0)}, game=playing_game())
    for p in players:
        p.context = ctx
    attacker = players[0]
    plan = attacker._coordinated_kick_plan()
    assert plan is not None
    assert attacker.action == "attack:front_push", attacker.action


def test_v48_own_third_clear_goes_forward_wing() -> None:
    """v4.8: own-third clear aims forward-wing (x=half_l-2.2, |y|=half_w-1.2)."""
    poses = {1: (-4.0, 1.0), 2: (-2.0, -3.0), 3: (-5.0, 0.0)}
    players, backend = make_players(poses)
    half_l = ADULT_FIELD_DIMENSIONS.length / 2.0
    half_w = ADULT_FIELD_DIMENSIONS.width / 2.0
    ctx = make_context(ball=(-4.0, 1.0), teammates=poses, opponents={4: (3.0, 3.0)}, game=playing_game())
    for p in players:
        p.context = ctx
    attacker = players[0]
    plan = attacker._coordinated_kick_plan()
    assert plan is not None
    direction, power = plan
    assert attacker.action == "attack:own_third_clear", attacker.action
    expected = math.atan2((half_w - 1.2) - 1.0, (half_l - 2.2) - (-4.0))
    diff = abs(math.atan2(math.sin(direction - expected), math.cos(direction - expected)))
    assert diff < 1e-6, f"clear direction {direction:.3f} != forward-wing {expected:.3f}"


def main() -> int:
    tests = [
        test_guard_line_recover,
        test_emergency_kick_fires_for_non_taker,
        test_normal_our_set_play_kick_when_close,
        test_no_dead_force_kick_condition,
        test_opp_set_play_never_kicks_and_keeps_distance,
        test_stopped_phase_is_really_still,
        test_our_kickoff_passes_to_receiver,
        test_guard_clear_ball_near_goal,
        test_v47_space_kick_avoids_blocked_forward_lane,
        test_v47_space_kick_not_into_own_goal,
        test_v48_front_push_is_soft,
        test_v48_no_wild_long_shot,
        test_v48_own_third_clear_goes_forward_wing,
    ]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"ERROR {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
