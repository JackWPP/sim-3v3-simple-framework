#!/usr/bin/env python3
"""Shot-lane audit: were our defenders on the actual shot line?

For each conceded goal (replay events), take the opponent's last touch before
the goal as the shot moment.  Reconstruct the shot line from the ball position
at that moment to the measured goal-line crossing point, then measure:
  * nearest non-keeper distance to the ball at shot moment
  * minimum corridor distance of our non-keepers to the shot line segment
  * keeper corridor distance

Usage: python3 tools/shot_lane_audit.py --dir /tmp/official
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_metrics import load_frames, load_json  # noqa: E402
TEAM = "Robot妙妙屋"
DT = 0.1

def bxy(f):
    b=f.get("ball") or {}; p=b.get("position") or b.get("pos")
    if isinstance(p,dict): return float(p.get("x",0.0)), float(p.get("y",0.0))
    if isinstance(p,(list,tuple)) and len(p)>=2: return float(p[0]),float(p[1])
    return None

def rob(f, side):
    for r in f.get("robots") or []:
        if r.get("side")==side and r.get("basePosition"):
            yield (r["basePosition"][0], r["basePosition"][1])

def seg_dist(p, a, b):
    ax,ay=a; bx,by=b; px,py=p
    dx,dy=bx-ax,by-ay
    L2=dx*dx+dy*dy
    if L2<=1e-9: return math.hypot(px-ax,py-ay)
    t=max(0.0,min(1.0,((px-ax)*dx+(py-ay)*dy)/L2))
    return math.hypot(px-(ax+t*dx), py-(ay+t*dy))

def process(root, uuid):
    det=load_json(os.path.join(root,uuid+".json"))
    mani=load_json(os.path.join(root,uuid+"-manifest.json"))
    frames=list(load_frames(mani, os.path.join(root,uuid+"-segments")))
    our="home" if ((det.get("home_team") or {}).get("name")==TEAM) else "away"
    opp="away" if our=="home" else "home"
    flip=1.0 if our=="home" else -1.0
    # frame series with times
    fs=[]
    for i,f in enumerate(frames):
        t=float(f.get("time", i*DT)); b=bxy(f)
        if b is None: continue
        fs.append((t, (b[0]*flip, b[1]*flip), [(p[0]*flip,p[1]*flip) for p in rob(f,our)]))
    def frame_at(t):
        if not fs: return None
        return min(fs, key=lambda r: abs(r[0]-t))
    events=mani.get("events") or []
    goals=[e for e in events if (e.get("type")=="goal" and ((e.get("actor") or {}).get("side"))==opp)]
    out=[]
    for g in goals:
        gt=float(g.get("simTime") or 0.0)
        touches=[e for e in events if e.get("type")=="ball_touch" and ((e.get("actor") or {}).get("side"))==opp
                 and gt-6.0 <= float(e.get("simTime") or 0.0) < gt]
        if not touches: continue
        st=float(touches[-1].get("simTime") or 0.0)
        f0=frame_at(st)
        # crossing point: first frame after goal where ball beyond -7.05
        cross=None
        for t,b,r in fs:
            if t >= gt-1.0 and b[0] < -7.05:
                cross=b; break
        if f0 is None or cross is None: continue
        # Prefer a true shot-release frame: ball speeding toward our goal from >1m out.
        rel=None
        for i in range(1,len(fs)):
            t,b = fs[i][0], fs[i][1]
            if not (gt-2.5 <= t < gt-0.05): continue
            tb, bb = fs[i-1][0], fs[i-1][1]
            dt = max(t-tb,1e-3)
            vx,vy = (b[0]-bb[0])/dt, (b[1]-bb[1])/dt
            sp = math.hypot(vx,vy)
            if sp > 3.5 and vx < -0.6*sp and b[0] > -6.5:
                rel=(t,b)
        if rel is not None:
            st, ball = rel[0], rel[1]
            f0 = frame_at(st)
            if f0 is None: continue
        t0, ball, robots = f0
        # keeper = our robot closest to own goal (min normalised x)
        if len(robots) < 3: continue
        keeper=min(robots,key=lambda p:p[0]); others=[p for p in robots if p is not keeper]
        d_ball=min(math.hypot(p[0]-ball[0],p[1]-ball[1]) for p in others) if others else None
        corr=[seg_dist(p, ball, cross) for p in others]
        corr_k=seg_dist(keeper, ball, cross)
        # v4.21 projection: defensive support target = ball + unit(ball->cross)*3.0 + perp*0.35
        dx, dy = cross[0]-ball[0], cross[1]-ball[1]
        d = math.hypot(dx, dy)
        # Only meaningful for shots from >=3 m out: support can stand 3 m along the line.
        if d > 1e-6 and ball[0] > -4.0:
            ux, uy = dx/d, dy/d
            along = 3.0
            px, py = -uy, ux
            proj = (ball[0]+ux*along+px*0.35, ball[1]+uy*along+py*0.35)
            proj_corr = seg_dist(proj, ball, cross)
            proj_dist_ball = math.hypot(proj[0]-ball[0], proj[1]-ball[1])
            proj_in_field = (-6.6 < proj[0] < 7.0) and (-4.1 < proj[1] < 4.1)
        else:
            proj_corr = proj_dist_ball = None; proj_in_field = False
        out.append({"uuid":uuid,"t":round(st,2),
                    "nearest_def_to_ball":round(d_ball,2) if d_ball is not None else None,
                    "min_corridor_def":round(min(corr),2) if corr else None,
                    "n_def_in_corridor_08":sum(1 for c in corr if c<=0.8),
                    "keeper_corridor":round(corr_k,2),
                    "proj_corridor_v421":round(proj_corr,2) if proj_corr is not None else None,
                    "proj_dist_ball_v421":round(proj_dist_ball,2) if proj_dist_ball is not None else None,
                    "proj_in_field_v421":proj_in_field,
                    "flight_s":round(gt-st,2)})
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--dir",default="/tmp/official"); ap.add_argument("--json-out",default="")
    a=ap.parse_args(); rows=[]
    for d in sorted(glob.glob(os.path.join(a.dir,"*-segments"))):
        u=os.path.basename(d)[:-len("-segments")]
        if len(u)<32: continue
        try: r=process(a.dir,u)
        except Exception as exc: print(f"[warn] {u[:8]}: {exc}"); continue
        for x in r:
            print(f"{x['uuid'][:8]} t={x['t']:6.1f} nearest_def_ball={x['nearest_def_to_ball']} corr_min={x['min_corridor_def']} n08={x['n_def_in_corridor_08']} keeper_corr={x['keeper_corridor']} flight={x['flight_s']}s")
        rows.extend(r)
    if rows:
        if not rows:
            print("NO_MATCHED_GOALS（本场无可由对手触球重建的丢球）")
            if a.json_out: json.dump(rows, open(a.json_out,"w"), indent=2)
            return
        print(f"TOTAL goals={len(rows)} corr<=0.8={sum(1 for r in rows if (r['min_corridor_def'] or 9)<0.8)} nearest_def_ball_med={statistics.median(r['nearest_def_to_ball'] for r in rows if r['nearest_def_to_ball'] is not None)}")
        proj=[r for r in rows if r.get('proj_corridor_v421') is not None]
        if proj:
            print(f"V421-PROJ goals={len(proj)} proj_corr<=0.8={sum(1 for r in proj if r['proj_corridor_v421']<=0.8)} proj_corr_med={statistics.median(r['proj_corridor_v421'] for r in proj)} proj_dist_ball_med={statistics.median(r['proj_dist_ball_v421'] for r in proj)} all_in_field={all(r['proj_in_field_v421'] for r in proj)}")
    if a.json_out: json.dump(rows, open(a.json_out,"w"), indent=2)

if __name__=="__main__": main()
