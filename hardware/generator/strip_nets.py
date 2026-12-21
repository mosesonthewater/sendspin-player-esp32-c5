"""Entfernt alle nicht gesperrten Leiterbahnen und Vias der angegebenen Netze (zum Neuverlegen).
   python.exe strip_nets.py NETZ1,NETZ2"""
import os
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))
nets = set(sys.argv[1].split(","))
board = pcbnew.LoadBoard(PCB)
victims = [t for t in board.GetTracks() if t.GetNetname() in nets and not t.IsLocked()]   # erst sammeln
for t in victims:
    board.Remove(t)
board.Save(PCB)
print("entfernt:", len(victims))
