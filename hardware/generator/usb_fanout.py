"""Feste Entflechtung direkt hinter der USB-C-Buchse J1, danach Neuverlegung der USB-Netze.

Der Autorouter hatte hinter der Buchse VBUS quer über die Datenpins und D- unter dem Steckergehäuse
durchgeführt. Dieses Skript entfernt alle USB-Netze (lokal um J1/U1/F1) samt der GND-Stiche hinter
der Buchse und setzt ein festes Muster:

- D- (A7/B7): je ein Stich nach innen auf ein Via, kurze Brücke auf In2.
- D+ (A6/B6): zwischen den D--Vias hindurch auf F.Cu, Brücke dahinter, Via nach unten.
- VBUS (A9/B4 links, A4/B9 rechts): je ein Via neben dem Pad, Verbindung auf B.Cu hinter den Datenpins.
- GND (A12/B1, A1/B12): je ein Via direkt zur GND-Lage In1.

Den Rest verlegt maze2.py (Befehlsfolge siehe Ausgabe). Das Sperrfeld MAZE_BLOCK hält F.Cu unter
dem Steckergehäuse frei.

   python.exe usb_fanout.py
"""
import os
import subprocess
import sys

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))
W = 0.127
VBUS_W = 0.4
GND_W = 0.25
NETS = ("USB_DP", "USB_DN", "USB_CC1", "USB_CC2", "USB_SHIELD", "VUSB", "VBUS")
GND_BOX = (28.5, 7.0, 42.5, 13.0)                  # GND-Bahnen hinter der Buchse (werden zu Vias)


def P(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


def geometry(b):
    j1 = b.FindFootprintByReference("J1")
    pads = {p.GetNumber(): p for p in j1.Pads()}
    xs = {k: pads[k].GetPosition().x / 1e6 for k in ("A6", "B6", "A7", "B7", "A9", "A4", "A12", "A1")}
    py = pads["A6"].GetPosition().y / 1e6
    end = py + pads["A6"].GetSize().y / 2e6           # Innenkante der Pinreihe
    return pads, xs, py, end


def is_pattern(t):
    """GND-Via/-Stich des Musters (gesperrt, an den GND-Pads der Buchse)."""
    p = t.GetPosition() if t.GetClass() == "PCB_VIA" else t.GetEnd()
    return t.IsLocked() and 29.5 < p.x / 1e6 < 38.5 and 7.0 < p.y / 1e6 < 10.0


def strip():
    b = pcbnew.LoadBoard(PCB)
    x0, y0, x1, y1 = GND_BOX
    n = 0
    for t in list(b.GetTracks()):
        if t.GetNetname() in NETS:
            # gesperrte Teile anderer Muster (z. B. place_fix am Lastschalter) außerhalb der Buchse stehen lassen
            p0 = t.GetPosition() if t.GetClass() == "PCB_VIA" else t.GetStart()
            if t.IsLocked() and not (29.0 <= p0.x / 1e6 <= 39.0 and 6.0 <= p0.y / 1e6 <= 11.5):
                continue
            b.Remove(t)
            n += 1
        elif t.GetNetname() == "GND" and not t.IsLocked() or t.GetNetname() == "GND" and is_pattern(t):
            s, e = t.GetStart(), t.GetEnd()
            if all(x0 <= p.x / 1e6 <= x1 and y0 <= p.y / 1e6 <= y1 for p in (s, e)):
                b.Remove(t)
                n += 1
    b.Save(PCB)
    print("entfernt:", n)


def main():
    # Entfernen in eigenem Prozess: nach board.Remove() sind die SWIG-Typen im selben Prozess unzuverlässig
    subprocess.run([sys.executable, os.path.abspath(__file__), "strip"], check=True)
    b = pcbnew.LoadBoard(PCB)
    pads, xs, py, end = geometry(b)
    net = {n: pads[p].GetNet() for n, p in (("DP", "A6"), ("DN", "A7"), ("VBUS", "A9"), ("GND", "A1"))}

    def seg(n, a, c, layer=pcbnew.F_Cu, w=W):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(P(*a)); t.SetEnd(P(*c)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(layer); t.SetNet(net[n])
        t.SetLocked(True)                             # Rip-up des Routers darf das Muster nicht anfassen
        b.Add(t)

    def via(n, x, y, d=0.55, drill=0.3):
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(P(x, y)); v.SetWidth(pcbnew.FromMM(d)); v.SetDrill(pcbnew.FromMM(drill))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(net[n])
        v.SetLocked(True)
        b.Add(v)

    vy = end + 0.127 + 0.275 + 0.03                   # D--Vias
    jy = end + 1.25                                   # D+-Brücke
    by = vy + 0.275 + 0.2 + VBUS_W / 2 + 0.05         # VBUS-Brücke auf B.Cu
    dpv = by + VBUS_W / 2 + 0.2 + 0.275 + 0.02        # D+-Via unter der VBUS-Brücke

    for k in ("A7", "B7"):                            # D-
        seg("DN", (xs[k], py), (xs[k], vy))
        via("DN", xs[k], vy)
    seg("DN", (xs["A7"], vy), (xs["B7"], vy), pcbnew.In2_Cu)
    for k in ("A6", "B6"):                            # D+
        seg("DP", (xs[k], py), (xs[k], jy))
    seg("DP", (xs["B6"], jy), (xs["A6"], jy))
    seg("DP", (xs["A7"], jy), (xs["A7"], dpv))
    via("DP", xs["A7"], dpv)

    vl, vr = (xs["A9"] - 0.05, end + 0.78), (xs["A4"] + 0.15, end + 0.58)    # VBUS
    for k, v in (("A9", vl), ("A4", vr)):
        seg("VBUS", (xs[k], py), v, w=VBUS_W)
        via("VBUS", *v, d=0.6)
    pts = [vl, (vl[0], by), (vr[0], by), vr]
    for a, c in zip(pts, pts[1:]):
        seg("VBUS", a, c, pcbnew.B_Cu, VBUS_W)

    for k, v in (("A12", (xs["A12"] - 0.2, end + 0.58)), ("A1", (xs["A1"] + 0.2, end + 0.53))):   # GND
        seg("GND", (xs[k], py), v, w=GND_W)
        via("GND", *v)
    b.Save(PCB)
    blk = f"{xs['A9'] - 0.6:.2f},0,{xs['A4'] + 0.6:.2f},{end - 1.5:.2f},F"
    print(f"USB-Fanout gesetzt: D--Vias y={vy:.3f}, D+-Brücke y={jy:.3f}, D+-Via y={dpv:.3f}, VBUS-Brücke (B.Cu) y={by:.3f}")
    print(f"MAZE_BLOCK={blk}")
    print("Reihenfolge: USB_DN,USB_DP -> USB_CC1,USB_CC2,USB_SHIELD -> VBUS,VUSB (MAZE_POWER_W=0.4)")


if __name__ == "__main__":
    strip() if sys.argv[1:] == ["strip"] else main()
