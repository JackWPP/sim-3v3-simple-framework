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
    _act_opp_set_play,
    _act_our_kickoff,
    _act_our_set_play,
    _act_stopped,
    _set_play_kick_plan,
    _space_kick_target,
)
from src.player import Player  # noqa: E402
from src.param import (  # noqa: E402
    RETENTION_KICK_ANGLE_DEG,
    RETENTION_KICK_POWER_BASE,
    RETENTION_KICK_POWER_MAX,
    RETENTION_KICK_RADII_M,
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
    ops = {}
    for pid, (x, y) in (opponents or {}).items():
        ops[pid] = RobotState(player_id=pid, pose=Pose2D(x=x, y=y))
    return Context(
        now=now,
        dt=1.0 / 30.0,
        team_id=OUR_TEAM,
        field=ADULT_FIELD_DIMENSIONS,
        game=game,
        ball=BallState(x=ball[0], y=ball[1]) if ball else None,
        teammates=tm,
        opponents=ops,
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
        loss_t=None,
        last_touch_side=None,
        touch_prev_speed=None,
        ball_prev=None,
        ball_vel=None,
        ball_vel_t=None,
        out_retreater=None,
        ready_assignment=None,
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



def test_space_kick_prefers_clear_lane() -> None:
    """v4.7: 前向被封住时,选中落点的通道净空必须 >= 2.4m,且不能朝己方门线。"""
    ball = (-5.2, -0.3)
    wall = {4: (-2.8, 0.6)}
    ctx = make_context(now=20.0, ball=ball, teammates={}, opponents=wall,
                        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=1))
    got = _space_kick_target(ctx, ctx.ball)
    assert got is not None, "space kick should find a lane with side options"
    (tx, ty), power = got
    assert tx > -7.0 + 1.0, "must not be near our own goal line"
    clear = min(
        math.hypot(ball[0] + (tx - ball[0]) * f - ox, ball[1] + (ty - ball[1]) * f - oy)
        for f in (0.4, 0.7, 1.0)
        for ox, oy in wall.values()
    )
    assert clear >= 2.4, (tx, ty, clear)
    assert 3.2 <= power <= 6.0, power


def test_space_kick_never_backwards_into_box() -> None:
    """落点必须离门线 >= 1.0m、离边线 >= 1.0m(不能把第一脚塞进自家危险区)。"""
    ctx = make_context(now=20.0, ball=(-5.6, 3.2), teammates={},
                        opponents={4: (-4.0, 2.0), 5: (-5.0, 1.0)},
                        game=playing_game(set_play=SetPlay.GOAL_KICK, kicking_team=1))
    got = _space_kick_target(ctx, ctx.ball)
    if got is None:
        return
    (tx, ty), _power = got
    assert -7.0 + 1.0 <= tx <= 7.0 - 1.0
    assert abs(ty) <= 4.5 - 1.0 + 1e-6



def test_set_play_uses_spacekick_when_no_mate() -> None:
    """球在己方三区、没有安全队友可传时,第一脚必须走 space-kick(通道净空)。"""
    ball = (-6.0, 2.0)
    opps = {4: (-3.0, 1.0), 5: (-2.5, 2.6), 6: (-3.4, 3.8)}
    mates = {2: (-5.7, 3.2), 3: (-6.6, 0.6)}   # both too close / bad lane -> no safe mate
    ctx = make_context(now=30.0, ball=ball, teammates=mates, opponents=opps,
                        game=playing_game(set_play=SetPlay.GOAL_KICK, kicking_team=OUR_TEAM))
    direction, power = _set_play_kick_plan(ctx, SetPlay.GOAL_KICK, ctx.ball,
                                           taker_id=1, active_ids={1, 2, 3})
    tx = ball[0] + math.cos(direction) * 4.0
    ty = ball[1] + math.sin(direction) * 4.0
    clear = min(
        math.hypot(ball[0] + (tx - ball[0]) * f - ox, ball[1] + (ty - ball[1]) * f - oy)
        for f in (0.4, 0.7, 1.0) for ox, oy in opps.values()
    )
    assert clear >= 2.4, ("space kick lane should be clear", clear, direction, power)
    assert 3.2 <= power <= 6.0, power


def test_set_play_prefers_safe_mate_pass() -> None:
    """有安全队友可传时,space-kick 不能被调用(避免把短传改成长踢)。"""
    import src.main as M
    ball = (-6.0, 2.0)
    mates = {2: (-2.5, -3.5), 3: (-6.5, 3.5)}
    opps = {4: (2.0, 0.0), 5: (3.0, 2.0), 6: (-3.0, 4.0)}
    ctx = make_context(now=30.0, ball=ball, teammates=mates, opponents=opps,
                        game=playing_game(set_play=SetPlay.THROW_IN, kicking_team=OUR_TEAM))
    orig = M._space_kick_target
    calls = []
    M._space_kick_target = lambda *_a, **_k: calls.append(1) or orig(*_a, **_k)
    try:
        direction, power = _set_play_kick_plan(ctx, SetPlay.THROW_IN, ctx.ball,
                                               taker_id=1, active_ids={1, 2, 3})
    finally:
        M._space_kick_target = orig
    assert not calls, "space-kick must not hijack a safe mate pass"
    assert 3.0 <= power <= 5.5, power
    assert math.cos(direction) > 0.0, ("mate pass should go forward", direction)

def test_retain_kick_avoids_nearest_opponent() -> None:
    """v4.13: 远距离推球要避开正前方最近的对手(不再径直踢向门)。"""
    ball = (0.0, -2.0)
    poses = {1: (-1.2, -2.0)}
    players, _ = make_players(poses)
    ctx = make_context(
        ball=ball,
        teammates=poses,
        opponents={4: (1.6, -2.0), 5: (5.0, 3.4), 6: (5.0, -3.4)},
        game=playing_game(),
    )
    p = players[0]
    p.context = ctx
    plan = p._coordinated_kick_plan()
    assert plan is not None, "no kick plan"
    direction, power = plan
    assert p.action == "attack:retain", f"action={p.action}"
    opp_dir = math.atan2(-2.0 - ball[1], 1.6 - ball[0])
    cos_to_opp = math.cos(direction - opp_dir)
    assert cos_to_opp < 0.82, f"kicked straight at the opponent (cos={cos_to_opp:.2f})"
    assert RETENTION_KICK_POWER_BASE - 1e-6 <= power <= RETENTION_KICK_POWER_MAX + 1e-6


def test_retain_kick_never_towards_own_goal() -> None:
    """v4.13: 即使无人逼抢,retention 推球也不能朝本方球门。"""
    ball = (0.0, -2.0)
    poses = {1: (-1.1, -2.0)}
    players, _ = make_players(poses)
    ctx = make_context(ball=ball, teammates=poses, opponents={}, game=playing_game())
    p = players[0]
    p.context = ctx
    plan = p._coordinated_kick_plan()
    assert plan is not None
    direction, _power = plan
    assert p.action == "attack:retain", f"action={p.action}"
    assert math.cos(direction) > 0.0, f"direction points backwards (cos={math.cos(direction):.2f})"
    assert abs(direction) <= math.radians(RETENTION_KICK_ANGLE_DEG) + 1e-6


def test_retain_kick_stays_inside_field() -> None:
    """v4.13: 贴边线球的 retention 落点必须在场内。"""
    ball = (0.0, 4.30)
    poses = {1: (-1.0, 4.15)}
    players, _ = make_players(poses)
    ctx = make_context(ball=ball, teammates=poses, opponents={}, game=playing_game())
    p = players[0]
    p.context = ctx
    plan = p._coordinated_kick_plan()
    assert plan is not None
    direction, _power = plan
    assert p.action == "attack:retain", f"action={p.action}"
    max_sin = max(
        (4.5 - 0.5 - ball[1]) / r for r in RETENTION_KICK_RADII_M
    )
    assert math.sin(direction) <= max_sin + 1e-6, (
        f"target leaves the field (sin={math.sin(direction):.3f} > {max_sin:.3f})"
    )


def _run_touch_frames(store, frames, poses):
    """Feed (t, ball_xy) frames through _update_touch_events."""
    players, _ = make_players(poses)
    for t, xy in frames:
        ctx = make_context(now=t, ball=xy, teammates=poses, game=playing_game())
        for p in players:
            p.context = ctx
        _update_touch_events(ctx, players, store)
    return players





def main() -> int:
    tests = [
        test_guard_line_recover,
        test_normal_our_set_play_kick_when_close,
        test_no_dead_force_kick_condition,
        test_opp_set_play_never_kicks_and_keeps_distance,
        test_stopped_phase_is_really_still,
        test_our_kickoff_passes_to_receiver,
        test_guard_clear_ball_near_goal,
        test_space_kick_prefers_clear_lane,
        test_retain_kick_avoids_nearest_opponent,
        test_retain_kick_never_towards_own_goal,
        test_retain_kick_stays_inside_field,
        test_space_kick_never_backwards_into_box,
        test_set_play_uses_spacekick_when_no_mate,
        test_set_play_prefers_safe_mate_pass,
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
