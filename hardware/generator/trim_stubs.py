"""Kürzt Leiterbahnen mit offenem Ende (DRC 'track_dangling') bis zum letzten Anschlusspunkt
(T-Abzweig, Via, Pad, Ende einer anderen Bahn). Ganz ohne Anschluss bleibt die Bahn unverändert.

   python.exe trim_stubs.py <drc.json>
"""
import json
import os
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))


def main():
    drc = json.load(open(sys.argv[1], encoding="utf-8"))
    ids = {v["items"][0]["uuid"] for v in drc["violations"] if v["type"] == "track_dangling"}
    board = pcbnew.LoadBoard(PCB)
    tracks = list(board.GetTracks())
    pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
    n = 0
    for t in tracks:
        if t.m_Uuid.AsString() not in ids or t.GetClass() != "PCB_TRACK":
            continue
        s, e = t.GetStart(), t.GetEnd()
        d = e - s
        L2 = float(d.x) ** 2 + float(d.y) ** 2
        if L2 == 0:
            continue

        def param(p):
            return ((p.x - s.x) * d.x + (p.y - s.y) * d.y) / L2

        # Anschlusspunkte auf dieser Bahn (Parameter 0..1)
        hits = []
        for o in tracks:
            if o is t or o.GetNetCode() != t.GetNetCode():
                continue
            if o.GetClass() == "PCB_VIA":
                cand = [o.GetPosition()]
            elif o.GetLayer() == t.GetLayer():
                cand = [o.GetStart(), o.GetEnd()]
            else:
                continue
            for p in cand:
                if t.HitTest(p, 1000):
                    hits.append(min(1.0, max(0.0, param(p))))
        steps = max(2, int(t.GetLength() / 20000))         # alle 0,02 mm prüfen, ob die Bahn ein Pad berührt
        for p in pads:
            if p.GetNetCode() == t.GetNetCode() and p.IsOnLayer(t.GetLayer()):
                for k in range(steps + 1):
                    f = k / steps
                    if p.HitTest(pcbnew.VECTOR2I(int(s.x + d.x * f), int(s.y + d.y * f)), 0):
                        hits.append(f)
        if not hits:
            continue
        lo, hi = min(hits), max(hits)
        start_open = lo > 1e-6
        end_open = hi < 1 - 1e-6
        if start_open == end_open:          # beide offen (ohne Anschluss) oder keins: nichts tun
            continue
        if end_open:
            t.SetEnd(pcbnew.VECTOR2I(int(s.x + d.x * hi), int(s.y + d.y * hi)))
        else:
            t.SetStart(pcbnew.VECTOR2I(int(s.x + d.x * lo), int(s.y + d.y * lo)))
        n += 1
        print(f"gekürzt: {t.GetNetname()} auf {t.GetLength() / 1e6:.2f} mm")
    board.Save(PCB)
    print("fertig:", n)


if __name__ == "__main__":
    main()
