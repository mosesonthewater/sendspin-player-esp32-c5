"""Audio-Nacharbeit: Entkopplung von DAC (U9), Analog-LDO (U4) und Oszillator (X1) direkt an die Pins.

Ablauf (jeder Schritt in eigenem Prozess wegen der SWIG-Typen nach board.Remove()):
  strip   betroffene Netze vollständig, GND-Bahnen/-Vias im Audio-Bereich entfernen
  move    Bauteile auf neue Positionen (Drehung so, dass das Versorgungs-Pad zum IC zeigt)
  clear   fremde Bahnen/Vias entfernen, die mit den neuen Pads kollidieren
  pattern feste, gesperrte Kurzverbindungen und GND-Vias setzen
Danach verlegt maze2.py den Rest (Analogausgang nur auf F.Cu: MAZE_LAYERS=F).

   python.exe audio_fix.py
"""
import json
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))
STATE = os.path.join(tempfile.gettempdir(), "sendspin_audio_fix_state.json")

STRIP_NETS = ["+3.3VA", "DAC_CAPP", "DAC_CAPM", "DAC_VNEG", "DAC_LDOO", "DAC_OUTL", "DAC_OUTR", "AOUT_L", "AOUT_R",
              "5V_ALDO", "+3V3_OSC", "SRC_BLS"]
GND_BOX = (68.5, 14.6, 88.0, 47.5)        # GND-Bahnen/-Vias hier entfernen (werden neu angebunden)

# ref: (x, y, {Netz: Seite}) – Seite = Richtung, in der das Pad mit diesem Netz liegen soll (N/S/E/W)
MOVES = {
    # DAC links (Pads der linken Reihe enden bei x = 77,9)
    "C52": (76.60, 21.075, {"+3.3VA": "E"}),        # CPVDD 100 nF an Pin 1
    "C49": (74.90, 22.375, {"DAC_CAPP": "N"}),      # Ladungspumpe, zweite Spalte (Bestückabstand zu C52/C50)
    "C50": (76.60, 23.675, {"DAC_VNEG": "E"}),      # VNEG an Pin 5
    "C54": (76.60, 25.625, {"+3.3VA": "E"}),        # AVDD 100 nF an Pin 8
    "C55": (79.00, 28.900, {"+3.3VA": "W"}),        # AVDD 10 µF unter dem DAC, GND zum AGND-Via
    "C53": (79.60, 19.300, {"+3.3VA": "W"}),        # CPVDD 10 µF über Pin 1
    # DAC rechts (Pads der rechten Reihe beginnen bei x = 85,1)
    "C56": (86.60, 21.075, {"+3.3VA": "W"}),        # DVDD 100 nF an Pin 20
    "C51": (86.60, 22.375, {"DAC_LDOO": "W"}),      # LDOO an Pin 18
    "C57": (85.60, 19.300, {"+3.3VA": "W"}),        # DVDD 10 µF
    # Analog-LDO U4 (Pin 5 OUT oben links, Pin 1 IN unten links)
    "C15": (83.05, 32.900, {"+3.3VA": "S"}),
    "C14": (83.05, 39.100, {"5V_ALDO": "N"}),
    # Oszillator X1 (Pin 4 VDD bei 73,46/41,0)
    "C40": (73.20, 38.950, {"+3V3_OSC": "W"}),
    "C41": (73.20, 37.900, {"+3V3_OSC": "W"}),
    # Analogausgang: 1 kΩ nahe am DAC, 1 nF nahe an der Klinke
    "R42": (74.60, 19.300, {"DAC_OUTL": "S"}),
    "R43": (72.90, 19.300, {"DAC_OUTR": "S"}),
    "C58": (75.70, 15.700, {"AOUT_L": "E"}),
    "C59": (72.90, 16.300, {"AOUT_R": "N"}),
    "R44": (75.70, 17.150, {"AOUT_L": "E"}),
    "R45": (71.00, 18.200, {"AOUT_R": "E"}),
    # SRC: BLS-Pulldown aus dem Ausgangsweg an Pin 35
    "R37": (75.30, 28.600, {"SRC_BLS": "W"}),
}

V = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
mm = lambda v: v / 1e6


def side_ok(fp, want):
    c = fp.GetPosition()
    for p in fp.Pads():
        s = want.get(p.GetNetname())
        if not s:
            continue
        dx, dy = mm(p.GetPosition().x - c.x), mm(p.GetPosition().y - c.y)
        if {"E": dx > 0.1, "W": dx < -0.1, "N": dy < -0.1, "S": dy > 0.1}[s] is False:
            return False
    return True


def strip():
    b = pcbnew.LoadBoard(PCB)
    x0, y0, x1, y1 = GND_BOX
    victims = []
    for t in b.GetTracks():
        if t.GetNetname() in STRIP_NETS and not t.IsLocked():
            victims.append(t)
        elif t.GetNetname() == "GND" and not t.IsLocked():
            pts = [t.GetPosition()] if t.GetClass() == "PCB_VIA" else [t.GetStart(), t.GetEnd()]
            if any(x0 <= mm(p.x) <= x1 and y0 <= mm(p.y) <= y1 for p in pts):
                victims.append(t)
    for t in victims:
        b.Remove(t)
    b.Save(PCB)
    print("strip: entfernt", len(victims))


def move():
    b = pcbnew.LoadBoard(PCB)
    for ref, (x, y, want) in MOVES.items():
        fp = b.FindFootprintByReference(ref)
        for rot in (0, 90, 180, 270):
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(V(x, y))
            if side_ok(fp, want):
                break
        else:
            print("WARNUNG: keine passende Drehung für", ref)
    # Kollisionen mit fremden Bahnen/Vias sammeln
    kill = set()
    tracks = list(b.GetTracks())
    for ref in MOVES:
        fp = b.FindFootprintByReference(ref)
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            bb.Inflate(pcbnew.FromMM(0.35))
            for t in tracks:
                if t.GetNetCode() == p.GetNetCode() or t.IsLocked():
                    continue
                if t.GetClass() == "PCB_VIA":
                    hit = bb.Contains(t.GetPosition())
                else:
                    hit = t.HitTest(bb, False)
                if hit:
                    kill.add(t.m_Uuid.AsString())
    b.Save(PCB)
    json.dump(sorted(kill), open(STATE, "w"))
    print("move: verschoben", len(MOVES), "– kollidierende Bahnen/Vias:", len(kill))


def clear():
    kill = set(json.load(open(STATE)))
    b = pcbnew.LoadBoard(PCB)
    victims = [t for t in b.GetTracks() if t.m_Uuid.AsString() in kill]
    nets = sorted({t.GetNetname() for t in victims})
    for t in victims:
        b.Remove(t)
    b.Save(PCB)
    print("clear: entfernt", len(victims), "aus", nets)


def pattern():
    b = pcbnew.LoadBoard(PCB)
    fps = {r: b.FindFootprintByReference(r) for r in list(MOVES) + ["U9", "U4", "X1", "U8"]}

    def pad(ref, key):
        f = fps[ref]
        return next(p for p in f.Pads() if p.GetNumber() == key or p.GetNetname() == key)

    def P(p):
        return mm(p.GetPosition().x), mm(p.GetPosition().y)

    def trk(net, pts, w):
        ni = b.FindNet(net)
        for a, c in zip(pts, pts[1:]):
            if math.dist(a, c) < 1e-4:
                continue
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(pcbnew.F_Cu)
            t.SetNet(ni); t.SetLocked(True)
            b.Add(t)

    def via(net, x, y):
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(V(x, y)); v.SetWidth(pcbnew.FromMM(0.55)); v.SetDrill(pcbnew.FromMM(0.3))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(b.FindNet(net)); v.SetLocked(True)
        v.SetFrontTentingMode(pcbnew.TENTING_MODE_TENTED); v.SetBackTentingMode(pcbnew.TENTING_MODE_TENTED)
        b.Add(v)

    W = 0.25
    # --- U9 GND-Pins: Via je Pin unter dem Gehäuse (Pads innen bei 79,375 / 83,625)
    for pn, (vx, vy) in (("3", (80.10, 22.375)), ("11", (82.90, 26.925)), ("16", (82.90, 23.675)), ("19", (82.90, 21.725))):
        x, y = P(pad("U9", pn))
        trk("GND", [(x, y), (vx, vy)], W)
        via("GND", vx, vy)
    x9, y9 = P(pad("U9", "9")); x10, y10 = P(pad("U9", "10"))
    trk("GND", [(x9, y9), (80.10, y9), (80.10, y10), (x10, y10)], W)
    via("GND", 80.10, (y9 + y10) / 2)
    # --- U9 links: Pin -> Kondensator, Kondensator-GND -> Via links
    for pn, cap, net in (("1", "C52", "+3.3VA"), ("2", "C49", "DAC_CAPP"), ("4", "C49", "DAC_CAPM"),
                         ("5", "C50", "DAC_VNEG"), ("8", "C54", "+3.3VA")):
        (px, py), (cx, cy) = P(pad("U9", pn)), P(next(p for p in fps[cap].Pads() if p.GetNetname() == net))
        trk(net, [(px, py), (cx, py), (cx, cy)], W)
    gx, gy = P(next(p for p in fps["C52"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (gx, gy - 0.925)], W)
    via("GND", gx, gy - 0.925)
    for cap in ("C50", "C54"):
        gx, gy = P(next(p for p in fps[cap].Pads() if p.GetNetname() == "GND"))
        trk("GND", [(gx, gy), (75.30, gy)], W)
        via("GND", 75.30, gy)
    # C53 (CPVDD 10 µF) senkrecht zu Pin 1, GND-Via darüber
    (px, py), (cx, cy) = P(pad("U9", "1")), P(next(p for p in fps["C53"].Pads() if p.GetNetname() == "+3.3VA"))
    trk("+3.3VA", [(cx, cy), (cx, py - 0.1), (px, py)], 0.3)
    gx, gy = P(next(p for p in fps["C53"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (gx, gy - 1.2)], W)
    via("GND", gx, gy - 1.2)
    # C55 (AVDD 10 µF) zu Pin 8
    (px, py), (cx, cy) = P(pad("U9", "8")), P(next(p for p in fps["C55"].Pads() if p.GetNetname() == "+3.3VA"))
    c54 = P(next(p for p in fps["C54"].Pads() if p.GetNetname() == "+3.3VA"))
    trk("+3.3VA", [(cx, cy), (77.30, cy - 0.75), (77.30, c54[1])], W)
    gx, gy = P(next(p for p in fps["C55"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (80.10, gy - 0.6), (80.10, 26.60)], W)
    # --- U9 rechts: Pin 20 -> C56, Pin 18 -> C51, GND beider über Pin 19
    for pn, cap, net in (("20", "C56", "+3.3VA"), ("18", "C51", "DAC_LDOO")):
        (px, py), (cx, cy) = P(pad("U9", pn)), P(next(p for p in fps[cap].Pads() if p.GetNetname() == net))
        trk(net, [(px, py), (cx, py), (cx, cy)], W)
    (px, py) = P(pad("U9", "19"))
    g56 = P(next(p for p in fps["C56"].Pads() if p.GetNetname() == "GND"))
    g51 = P(next(p for p in fps["C51"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(px, py), (g56[0], py)], W)
    trk("GND", [g56, (g56[0], py), g51], W)
    # C57 (DVDD 10 µF) über C56, zu Pin 20; GND-Via darüber
    (px, py), (cx, cy) = P(pad("U9", "20")), P(next(p for p in fps["C57"].Pads() if p.GetNetname() == "+3.3VA"))
    trk("+3.3VA", [(cx, cy), (cx, py)], 0.3)
    gx, gy = P(next(p for p in fps["C57"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (gx, gy - 1.2)], W)
    via("GND", gx, gy - 1.2)
    # --- U4: C15 an Pin 5 (OUT), C14 an Pin 1 (IN), GND-Vias außen
    (px, py), (cx, cy) = P(pad("U4", "5")), P(next(p for p in fps["C15"].Pads() if p.GetNetname() == "+3.3VA"))
    trk("+3.3VA", [(cx, cy), (px, py)], 0.3)
    gx, gy = P(next(p for p in fps["C15"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (gx, gy - 0.95)], W)
    via("GND", gx, gy - 0.95)
    (px, py), (cx, cy) = P(pad("U4", "1")), P(next(p for p in fps["C14"].Pads() if p.GetNetname() == "5V_ALDO"))
    trk("5V_ALDO", [(cx, cy), (px, py)], 0.3)
    gx, gy = P(next(p for p in fps["C14"].Pads() if p.GetNetname() == "GND"))
    g2 = P(pad("U4", "2"))
    trk("GND", [(gx, gy), (g2[0], gy), g2], W)
    trk("GND", [(g2[0], gy), (g2[0] + 0.9, gy)], W)
    via("GND", g2[0] + 0.9, gy)
    # --- X1: C40/C41 an Pin 4 (VDD), GND beider auf ein Via
    (px, py) = P(pad("X1", "4"))
    v40 = P(next(p for p in fps["C40"].Pads() if p.GetNetname() == "+3V3_OSC"))
    v41 = P(next(p for p in fps["C41"].Pads() if p.GetNetname() == "+3V3_OSC"))
    trk("+3V3_OSC", [v41, v40, (v40[0], py - 0.6), (px, py - 0.6), (px, py)], W)
    g40 = P(next(p for p in fps["C40"].Pads() if p.GetNetname() == "GND"))
    g41 = P(next(p for p in fps["C41"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [g41, g40, (g40[0] + 0.95, g40[1])], W)
    via("GND", g40[0] + 0.95, g40[1])
    # --- R37 (SRC_BLS) an U8 Pin 35, GND-Via rechts
    (px, py), (cx, cy) = P(pad("U8", "35")), P(next(p for p in fps["R37"].Pads() if p.GetNetname() == "SRC_BLS"))
    trk("SRC_BLS", [(px, py), (cx, py), (cx, cy)], 0.2)
    gx, gy = P(next(p for p in fps["R37"].Pads() if p.GetNetname() == "GND"))
    trk("GND", [(gx, gy), (gx + 0.9, gy)], W)
    via("GND", gx + 0.9, gy)
    # --- Analogausgang DAC -> 1 kΩ: zwei parallele Bahnen nach links, dann nach oben (links an C49 vorbei)
    trk("DAC_OUTL", [P(pad("U9", "6")), (74.20, 24.325), (74.20, 20.30), (74.60, 19.90), P(pad("R42", "DAC_OUTL"))], 0.2)
    trk("DAC_OUTR", [P(pad("U9", "7")), (73.60, 24.975), (73.60, 20.40), (72.90, 19.95), P(pad("R43", "DAC_OUTR"))], 0.2)
    b.Save(PCB)
    print("pattern: gesetzt")


def segd(p, a, c):
    dx, dy = c[0] - a[0], c[1] - a[1]
    L2 = dx * dx + dy * dy or 1e-12
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def seg2(a, b_, c, d):
    return min(segd(a, c, d), segd(b_, c, d), segd(c, a, b_), segd(d, a, b_))


def shape(t):
    if t.GetClass() == "PCB_VIA":
        p = (mm(t.GetPosition().x), mm(t.GetPosition().y))
        return None, p, p, mm(t.GetWidth(pcbnew.F_Cu)) / 2
    return t.GetLayer(), (mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y)), mm(t.GetWidth()) / 2


def clear2():
    """Fremde, nicht gesperrte Bahnen/Vias entfernen, die dem gesetzten Muster zu nahe kommen."""
    b = pcbnew.LoadBoard(PCB)
    x0, y0, x1, y1 = GND_BOX
    mine = [t for t in b.GetTracks() if t.IsLocked() and
            any(x0 <= v <= x1 for v in (mm(t.GetPosition().x),)) and y0 <= mm(t.GetPosition().y) <= y1]
    shapes = [(t.GetNetCode(), shape(t)) for t in mine]
    victims = []
    for t in b.GetTracks():
        if t.IsLocked():
            continue
        l2, a2, c2, r2 = shape(t)
        for code, (l1, a1, c1, r1) in shapes:
            if code == t.GetNetCode():
                continue
            if l1 is not None and l2 is not None and l1 != l2:
                continue
            if seg2(a1, c1, a2, c2) < r1 + r2 + 0.2:
                victims.append(t)
                break
    nets = sorted({t.GetNetname() for t in victims})
    for t in victims:
        b.Remove(t)
    b.Save(PCB)
    print("clear2: entfernt", len(victims), "aus", nets)


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step == "all":
        for s in ("strip", "move", "clear", "pattern", "clear2"):
            subprocess.run([sys.executable, os.path.abspath(__file__), s], check=True)
    else:
        {"strip": strip, "move": move, "clear": clear, "pattern": pattern, "clear2": clear2}[step]()
