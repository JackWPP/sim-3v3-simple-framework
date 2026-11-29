#!/usr/bin/env python3
"""Second-man audit around conceded goals (no login, replay frames only).

Detects conceded goals by ball crossing our goal line (normalised own goal
x=-7) and, for the 3 seconds before, counts our non-keeper robots inside our
defensive third (x<-2.33) and inside our penalty area (x<-4, |y|<3).

Usage: python3 tools/second_man_audit.py --dir /tmp/official
"""
from __future__ import annotations
import argparse, glob, json, math, os, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from official_metrics import load_frames, load_json  # noqa: E402
TEAM = "Robot妙妙屋"
DT = 0.1
LOOKBACK = 30

def bxy(f):
    b=f.get("ball") or {}; p=b.get("position") or b.get("pos")
    if isinstance(p,dict): return float(p.get("x",0.0)), float(p.get("y",0.0))
    if isinstance(p,(list,tuple)) and len(p)>=2: return float(p[0]),float(p[1])
    return None

def rob(f, side):
    for r in f.get("robots") or []:
        if r.get("side")==side and r.get("basePosition"):
            yield (r["basePosition"][0], r["basePosition"][1])

def process(root, uuid):
    det=load_json(os.path.join(root,uuid+".json"))
    mani=load_json(os.path.join(root,uuid+"-manifest.json"))
    frames=list(load_frames(mani, os.path.join(root,uuid+"-segments")))
    our="home" if ((det.get("home_team") or {}).get("name")==TEAM) else "away"
    flip=1.0 if our=="home" else -1.0
    seq=[]
    for i,f in enumerate(frames):
        b=bxy(f); rs=list(rob(f,our))
        if b is None or len(rs)<3: continue
        seq.append((i, float(f.get("time", i*DT)), b[0]*flip, b[1]*flip,
                    [(p[0]*flip,p[1]*flip) for p in rs]))
    # goal moments from replay events (scored by opponent)
    opp_side = "away" if our == "home" else "home"
    goals=[]
    for ev in mani.get("events") or []:
        if (ev.get("type") or "") != "goal": continue
        actor = ev.get("actor") or {}
        if (actor.get("side") or "") != opp_side: continue
        st = float((ev.get("simTime") or 0.0))
        # nearest seq index at/after sim time
        idx = min(range(len(seq)), key=lambda k: abs(seq[k][1]-st)) if seq else None
        if idx is not None: goals.append(idx)
    rows=[]
    for g in goals:
        win=seq[max(0,g-LOOKBACK):g+1]
        if not win: continue
        nonkeeper=[]
        pa=[]; third=[]
        for i,t,bx,by,rs in win:
            keeper=min(rs,key=lambda p:p[0])
            others=[p for p in rs if p is not keeper]
            third.append(sum(1 for p in others if p[0] < -2.33))
            pa.append(sum(1 for p in others if p[0] < -4.0 and abs(p[1]) < 3.0))
        rows.append({"t": round(seq[g][1],2),
                     "third_avg": round(statistics.mean(third),2),
                     "pa_avg": round(statistics.mean(pa),2),
                     "pa_zero_frames": sum(1 for v in pa if v==0),
                     "frames": len(win)})
    return our, rows

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--dir",default="/tmp/official"); ap.add_argument("--json-out",default="")
    a=ap.parse_args(); root=a.dir; allrows=[]
    for d in sorted(glob.glob(os.path.join(root,"*-segments"))):
        u=os.path.basename(d)[:-len("-segments")]
        if len(u)<32: continue
        try: our,rows=process(root,u)
        except Exception as exc: print(f"[warn] {u[:8]}: {exc}"); continue
        if not rows: print(f"{u[:8]} {our}: 0 conceded"); continue
        print(f"{u[:8]} {our}: conceded={len(rows)}")
        for r in rows:
            print(f"   t={r['t']:6.1f}s third_avg={r['third_avg']} pa_avg={r['pa_avg']} pa_zero={r['pa_zero_frames']}/{r['frames']}")
            allrows.append({"uuid":u,**r})
    if allrows:
        print(f"TOTAL conceded={len(allrows)} third_avg_med={statistics.median(r['third_avg'] for r in allrows)} pa_avg_med={statistics.median(r['pa_avg'] for r in allrows)} pa_zero_frames_total={sum(r['pa_zero_frames'] for r in allrows)}/{sum(r['frames'] for r in allrows)}")
    if a.json_out: json.dump(allrows, open(a.json_out,"w"), indent=2)

if __name__=="__main__": main()
