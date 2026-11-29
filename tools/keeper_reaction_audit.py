#!/usr/bin/env python3
"""Strict keeper reaction audit: only ball frames heading at our goal.

For each archive: normalise so own goal is x=-7. Keep ball frames with
-7 < x < -5.0 and closing speed toward goal vx<0, time-to-line t=(x+7)/(-vx) in (0,0.8].
A frame is "on target" if predicted crossing |y + vy*t| < 1.3.
For on-target frames report keeper-ball lateral gap and whether the keeper
could physically close it: gap <= 0.8 + 1.2*t (assume 0.8m reach + 1.2 m/s).
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_metrics import load_frames, load_json  # noqa: E402
TEAM = "Robot妙妙屋"
DT = 0.1

def bxy(f):
    b = f.get("ball") or {}; p = b.get("position") or b.get("pos")
    if isinstance(p, dict): return float(p.get("x",0.0)), float(p.get("y",0.0))
    if isinstance(p,(list,tuple)) and len(p)>=2: return float(p[0]), float(p[1])
    return None

def rob(f, side):
    for r in f.get("robots") or []:
        if r.get("side")==side and r.get("basePosition"):
            yield (r["basePosition"][0], r["basePosition"][1])

def process(root, uuid):
    det = load_json(os.path.join(root, uuid+".json"))
    mani = load_json(os.path.join(root, uuid+"-manifest.json"))
    frames = list(load_frames(mani, os.path.join(root, uuid+"-segments")))
    our = "home" if ((det.get("home_team") or {}).get("name")==TEAM) else "away"
    flip = 1.0 if our=="home" else -1.0
    ball = []
    for i,f in enumerate(frames):
        b=bxy(f)
        if b is None: continue
        rs=list(rob(f,our))
        if len(rs)<3: continue
        keeper=min(rs,key=lambda p:p[0]*flip)
        ball.append((i, b[0]*flip, b[1]*flip, keeper[0]*flip, keeper[1]*flip))
    rows={}
    for idx in range(1,len(ball)):
        i,bx,by,kx,ky = ball[idx]
        _,px,py,_,_ = ball[idx-1]
        vx=(bx-px)/DT; vy=(by-py)/DT
        if not (-7.0 < bx < -5.0) or vx >= -0.3: continue
        t=(bx+7.0)/(-vx)
        if not (0 < t <= 0.8): continue
        cy=by+vy*t
        if abs(cy) >= 1.3: continue
        gap=abs(by-ky)
        reachable = gap <= 0.8 + 1.2*t
        r=rows.setdefault(uuid,{"on_target":0,"gap_gt06":0,"unreachable":0,"gaps":[],"t":[]})
        r["on_target"]+=1; r["gaps"].append(gap); r["t"].append(t)
        if gap>0.6: r["gap_gt06"]+=1
        if not reachable: r["unreachable"]+=1
    out=[]
    for u,r in rows.items():
        n=r["on_target"]
        out.append({"uuid":u,"our":our,"on_target":n,"gap_gt06":r["gap_gt06"],
                    "gap_gt06_pct":round(100.0*r["gap_gt06"]/n,1) if n else None,
                    "unreachable":r["unreachable"],
                    "gap_med":round(statistics.median(r["gaps"]),2) if r["gaps"] else None,
                    "t_med":round(statistics.median(r["t"]),2) if r["t"] else None})
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--dir",default="/tmp/official"); ap.add_argument("--json-out",default="")
    a=ap.parse_args(); root=a.dir; allout=[]
    for d in sorted(glob.glob(os.path.join(root,"*-segments"))):
        u=os.path.basename(d)[:-len("-segments")]
        if len(u)<32: continue
        try: res=process(root,u)
        except Exception as exc: print(f"[warn] {u[:8]}: {exc}"); continue
        for r in res:
            allout.append(r)
            print(f"{r['uuid'][:8]} {r['our']}: on_target={r['on_target']} gap>0.6={r['gap_gt06_pct']}% unreachable={r['unreachable']} gap_p50={r['gap_med']} t_p50={r['t_med']}")
    n=sum(r["on_target"] for r in allout); g=sum(r["gap_gt06"] for r in allout); un=sum(r["unreachable"] for r in allout)
    print(f"TOTAL on_target={n} gap>0.6={g} ({100.0*g/n:.1f}%) unreachable={un} ({100.0*un/n:.1f}%)" if n else "no data")
    if a.json_out: json.dump(allout, open(a.json_out,"w"), indent=2)

if __name__ == "__main__": main()
