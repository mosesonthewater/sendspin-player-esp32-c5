"""Autorouting mit FreeRouting über Specctra DSN/SES.

    python.exe routing.py export <dsn>
    python.exe routing.py import <ses>
"""
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))


def main():
    cmd, path = sys.argv[1], sys.argv[2]
    board = pcbnew.LoadBoard(PCB)
    if cmd == "export":
        ok = pcbnew.ExportSpecctraDSN(board, path)
        print("DSN-Export:", ok, path)
    elif cmd == "import":
        ok = pcbnew.ImportSpecctraSES(board, path)
        print("SES-Import:", ok)
        if ok:
            board.Save(PCB)
            n_tracks = sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_TRACK")
            n_vias = sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_VIA")
            print(f"Leiterbahnen: {n_tracks}, Vias: {n_vias}")


if __name__ == "__main__":
    main()
