"""Entfernt Leiterbahnen/Vias nach UUID-Anfang (z. B. aus einem DRC-Bericht).
   python.exe remove_items.py <uuid-anfang> [<uuid-anfang> ...]"""
import os
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))
board = pcbnew.LoadBoard(PCB)
prefixes = sys.argv[1:]
# erst sammeln, dann entfernen: nach board.Remove() sind die übrigen SWIG-Objekte unzuverlässig
victims = [t for t in board.GetTracks()
           if any(t.m_Uuid.AsString().startswith(p) for p in prefixes) and not t.IsLocked()]
for t in victims:
    board.Remove(t)
board.Save(PCB)
print("entfernt:", len(victims))
