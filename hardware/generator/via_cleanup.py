"""Räumt nach dem Routen anhand eines DRC-Berichts auf:
- doppelte/zu nahe Vias im selben Netz (Bohrabstand < 0,254 mm): Bahnen auf das verbleibende Via umhängen
- zu nahe Vias verschiedener Netze (< 0,5 mm Bohrabstand): eines wegschieben, Bahnenden mitziehen
- Vias, die nur auf einer Lage angeschlossen sind, und Stichleitungen ohne Anschluss (nicht GND)

   python.exe via_cleanup.py <drc.json> [--tracks] [--no-move] [--move-other <uuid-anfang>,...]
--no-move: zu nahe Vias verschiedener Netze nicht verschieben, nur deren Netze ausgeben (zum Neuverlegen).
Stichleitungen nur mit --tracks (danach DRC prüfen: es darf nichts zusätzlich offen sein).
--move-other: bei diesen Vias statt ihrer das jeweils andere Via verschieben.
"""
import json
import math
import os
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))
SAME, DIFF = 0.254, 0.5


def main():
    drc = json.load(open(sys.argv[1], encoding="utf-8"))
    do_tracks = "--tracks" in sys.argv
    no_move = "--no-move" in sys.argv
    reroute = set()
    other = []
    if "--move-other" in sys.argv:
        other = sys.argv[sys.argv.index("--move-other") + 1].split(",")
    board = pcbnew.LoadBoard(PCB)
    items = {t.m_Uuid.AsString(): t for t in board.GetTracks()}
    remove = {}
    moved = set()

    def pos(v):
        return v.GetPosition().x / 1e6, v.GetPosition().y / 1e6

    def move_via(v, nx, ny):
        old = v.GetPosition()
        new = pcbnew.VECTOR2I(pcbnew.FromMM(nx), pcbnew.FromMM(ny))
        for t in board.GetTracks():
            if t.GetClass() == "PCB_TRACK" and t.GetNetCode() == v.GetNetCode():
                if t.GetStart() == old:
                    t.SetStart(new)
                if t.GetEnd() == old:
                    t.SetEnd(new)
        v.SetPosition(new)

    for v in drc["violations"]:
        typ = v["type"]
        ids = [i["uuid"] for i in v["items"]]
        if typ in ("hole_to_hole", "holes_co_located") and len(ids) == 2 and all(i in items for i in ids):
            a, b = items[ids[0]], items[ids[1]]
            if a.GetClass() != "PCB_VIA" or b.GetClass() != "PCB_VIA" or ids[0] in remove or ids[1] in remove:
                continue
            if a.IsLocked() and not b.IsLocked() or any(a.m_Uuid.AsString().startswith(o) for o in other):
                a, b = b, a
            if a.IsLocked() or a.m_Uuid.AsString() in moved:
                continue
            (ax, ay), (bx, by) = pos(a), pos(b)
            d = math.hypot(ax - bx, ay - by)
            drill = (a.GetDrillValue() + b.GetDrillValue()) / 2e6
            if a.GetNetCode() == b.GetNetCode():
                if d - drill < SAME:
                    move_via(a, bx, by)          # Bahnen an b hängen, a entfällt
                    remove[a.m_Uuid.AsString()] = a
                    print(f"zusammengelegt {a.GetNetname()} ({ax:.2f},{ay:.2f}) -> ({bx:.2f},{by:.2f})")
            else:
                need = DIFF + drill + 0.02
                if d < need and no_move:
                    reroute.add(a.GetNetname())
                elif d < need:
                    k = (need - d) / max(d, 1e-6)
                    nx, ny = ax + (ax - bx) * k, ay + (ay - by) * k
                    move_via(a, nx, ny)
                    moved.add(a.m_Uuid.AsString())
                    print(f"verschoben {a.GetNetname()} um {need - d:.3f} mm weg von {b.GetNetname()}")
        elif typ == "via_dangling" and ids[0] in items:
            t = items[ids[0]]
            if t.GetNetname() != "GND" and not t.IsLocked():
                remove[ids[0]] = t
                print(f"Via ohne zweite Lage entfernt: {t.GetNetname()} {pos(t)}")
        elif typ == "track_dangling" and do_tracks and ids[0] in items:
            t = items[ids[0]]
            if t.GetNetname() != "GND" and not t.IsLocked():
                remove[ids[0]] = t
                print(f"Stichleitung entfernt: {t.GetNetname()} {t.GetLength() / 1e6:.2f} mm")
    for t in remove.values():
        board.Remove(t)
    board.Save(PCB)
    print(f"fertig: {len(remove)} entfernt, {len(moved)} verschoben")
    if reroute:
        print("NEU_VERLEGEN=" + ",".join(sorted(reroute)))


if __name__ == "__main__":
    main()
