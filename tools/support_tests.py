#!/usr/bin/env python3
"""Synthetic tests for support() defensive positioning (v4.21).

Builds a fake backend + Context, calls Player.support(), and checks that in
defensive mode the support target sits close to the ball->own-goal shot line
(<=0.8 m corridor) instead of 1.5 m off it.
"""
from __future__ import annotations
import math, sys, types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_fw = types.ModuleType("booster_agent_framework")
class _AgentBase:  # noqa: N801
    def __init__(self, *_a, **_k): pass
class _AgentFeatures:  # noqa: N801
    def __init__(self, *_a, **_k): pass
_fw.AgentBase = _AgentBase
_fw.AgentFeatures = _AgentFeatures
sys.modules.setdefault("booster_agent_framework", _fw)

from src.framework.types import ADULT_FIELD_DIMENSIONS, BallState, Context, GameControlState, GameState, Pose2D, RobotState, TeamState  # noqa: E402
from src.player import Player  # noqa: E402

OUR = 1

class FakeBackend:
    def __init__(self):
        self.mode = "walk"; self.fall_down_state = "normal"; self.fall_down_recoverable = True
        self.is_getting_up = False; self.velocities = []; self.kicks = []
    def set_velocity(self, vx, vy, vyaw): self.velocities.append((vx, vy, vyaw))
    def kick(self, d, p, bx, by): self.kicks.append((d, p))
    def release_kick(self): pass
    def request_mode(self, m): self.mode = m
    def get_up(self): pass

def seg_dist(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay; L2 = dx*dx + dy*dy
    t = 0.0 if L2 <= 1e-9 else max(0.0, min(1.0, ((px-ax)*dx + (py-ay)*dy) / L2))
    return math.hypot(px - (ax + t*dx), py - (ay + t*dy))

def run_case():
    backend = FakeBackend()
    player = Player(2, SimpleNamespace(team_id=OUR), backend)
    poses = {1: (-6.6, 0.0), 2: (-4.2, 2.2), 3: (1.0, 0.5)}
    tm = {pid: RobotState(player_id=pid, pose=Pose2D(x=x, y=y)) for pid, (x, y) in poses.items()}
    teams = (TeamState(team_number=1, score=0), TeamState(team_number=2, score=0))
    game = GameControlState(state=GameState.PLAYING, secs_remaining=600, secondary_time=0,
                            teams=teams, kicking_team=255, stopped=False)
    ctx = Context(now=10.0, dt=1/30, team_id=OUR, field=ADULT_FIELD_DIMENSIONS, game=game,
                  ball=BallState(x=-3.0, y=0.6), teammates=tm, opponents={})
    player.context = ctx
    captured = []
    player.move_to_position = lambda t: captured.append(t)  # type: ignore[assignment]
    player.support(primary_pose=(-4.0, 1.0))
    assert captured, "support produced no target"
    tgt = captured[-1]
    # ball (-3.0,0.6), own goal (-7,0): target must sit close to this shot line
    corridor = seg_dist(tgt, (-3.0, 0.6), (-7.0, 0.0))
    dist_ball = math.hypot(tgt[0] + 3.0, tgt[1] - 0.6)
    assert corridor <= 0.8, f"defensive support too far from shot line: {corridor:.2f}m"
    # regulation safety: never inside the 3 m inactive-ball zone
    assert dist_ball >= 3.1, f"support too close to ball (M-05 risk): {dist_ball:.2f}m"
    print(f"support target={tgt} corridor={corridor:.2f}m dist_ball={dist_ball:.2f}m")
    return True

def main():
    ok = run_case()
    print("PASS support defensive positioning (v4.21)" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
