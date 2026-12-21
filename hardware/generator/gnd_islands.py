"""Bindet abgetrennte Stücke der oberen GND-Fläche an die GND-Ebene (In1) an.

Ein Flächenstück gilt als angebunden, wenn darin ein GND-Via oder ein GND-Durchsteckpad liegt.
Für jedes andere Stück bekommen seine GND-Pads einen Stummel mit Via (maze2.fanout).
Danach neu füllen (kicad-cli pcb drc --refill-zones --save-board).

   python.exe gnd_islands.py <tmp.json>
"""
import json
import os
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))


def main():
    out = sys.argv[1]
    board = pcbnew.LoadBoard(PCB)
    gnd = board.FindNet("GND").GetNetCode()
    anchors = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetCode() == gnd]
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetNetCode() != gnd:
                continue
            if p.GetDrillSize().x > 0:
                anchors.append(p.GetPosition())
            elif p.IsOnLayer(pcbnew.F_Cu):
                pads.append((fp.GetReference(), p.GetNumber(), p.GetPosition()))
    items = []
    for z in board.Zones():
        if z.GetIsRuleArea() or z.GetNetCode() != gnd or z.GetLayer() != pcbnew.F_Cu:
            continue
        polys = z.GetFilledPolysList(pcbnew.F_Cu)
        for i in range(polys.OutlineCount()):
            ol = polys.Outline(i)
            if any(ol.PointInside(a) for a in anchors):
                continue
            inside = [(r, n, p) for r, n, p in pads if ol.PointInside(p)]
            print(f"Flächenstück ohne Via: {len(inside)} GND-Pads", [f"{r}.{n}" for r, n, _ in inside])
            for r, n, p in inside:
                items.append({"description": f"Pad {n} [GND] von {r} auf F.Cu",
                              "pos": {"x": p.x / 1e6, "y": p.y / 1e6}})
    # Format wie ein DRC-Bericht, damit maze2.fanout es lesen kann (je Pad ein Eintrag)
    json.dump({"unconnected_items": [{"items": [it, it]} for it in items], "violations": []},
              open(out, "w", encoding="utf-8"), indent=1)
    if items:
        subprocess.run([sys.executable, os.path.join(HERE, "maze2.py"), "fanout", out, "GND"], check=True)
    else:
        print("alle Flächenstücke angebunden")


if __name__ == "__main__":
    main()
