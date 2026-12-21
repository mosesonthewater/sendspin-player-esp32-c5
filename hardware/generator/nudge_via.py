"""Verschiebt ein Via (UUID-Anfang) um <dist> mm weg von einem anderen Via und zieht die
angeschlossenen Leiterbahnenden mit.   python.exe nudge_via.py <uuid-move> <uuid-fixed> <dist>"""
import math
import os
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))


def main():
    mv, fx, dist = sys.argv[1], sys.argv[2], float(sys.argv[3])
    board = pcbnew.LoadBoard(PCB)
    vias = {t.m_Uuid.AsString(): t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"}
    a = next(v for k, v in vias.items() if k.startswith(mv))
    b = next(v for k, v in vias.items() if k.startswith(fx))
    pa, pb = a.GetPosition(), b.GetPosition()
    dx, dy = pa.x - pb.x, pa.y - pb.y
    L = math.hypot(dx, dy)
    shift = pcbnew.FromMM(dist)
    new = pcbnew.VECTOR2I(int(pa.x + dx / L * shift), int(pa.y + dy / L * shift))
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetNetCode() == a.GetNetCode():
            if t.GetStart() == pa:
                t.SetStart(new)
            if t.GetEnd() == pa:
                t.SetEnd(new)
    a.SetPosition(new)
    board.Save(PCB)
    print("verschoben um", dist, "mm")


if __name__ == "__main__":
    main()
