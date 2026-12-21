"""Entkopplung und Leistungsteile direkt an die Pins setzen (nach `layout.py place`, vor dem Routing).

Eintrag: (Bauteil, Bezugsbauteil, Pin, Netz des Pads, das zum Pin zeigt, Richtung, Zusatzabstand, Versatz, GND-Via)
- Richtung "A" = automatisch vom Bauteilmittelpunkt zum Pin; sonst N/S/E/W.
- Der Abstand wächst in 0,05-mm-Schritten, bis sich die Bestückflächen (Courtyards) nicht mehr überlappen.
- Versatz: quer zur Richtung, positiv = nach rechts bzw. unten.
Danach: Kleinteile, die im Weg stehen, weichen aus; kurze, gesperrte Bahnen Pin -> Pad; GND-Via am GND-Pad
an der ersten freien Stelle.

   python.exe place_fix.py
"""
import math
import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))
V = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
mm = lambda v: v / 1e6
DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}

ENTRIES = [
    # Schaltregler U3 (TLV62569: 1 EN, 2 GND, 3 SW, 4 VIN, 5 FB): Spule links an SW, Eingang unter/rechts von VIN
    ("L2", "U3", "3", "BUCK_SW", "W", 0.0, 0.95, False),
    ("C13", "L2", "2", "+3V3", "S", 0.0, 0.0, True),
    ("C10", "U3", "4", "+5V", "S", 0.0, 0.0, True),
    ("C11", "U3", "4", "+5V", "E", 0.0, 0.0, True),
    # USB-Lastschalter U2 (TPS22918): CIN an VIN, CT direkt am Pin
    ("C2", "U2", "1", "VUSB", "A", 0.0, 0.0, True),
    ("C3", "U2", "4", "USB_SS", "A", 0.0, 0.0, True),
    # ESP32-C5: 100 nF direkt an 3V3 (Pin 2), 22 µF darüber
    ("C19", "U6", "2", "+3V3", "W", 0.0, 0.0, True),
    ("C18", "U6", "2", "+3V3", "W", 0.0, -2.2, True),
    # SRC4382: 100 nF an den Versorgungspins 9, 33, 42 (+3V3) und 17 (+1V8); C43 an Pin 18 = CPM (Modus-Pin, an +3V3)
    ("C42", "U8", "9", "+3V3", "W", 0.0, 0.0, True),
    ("C43", "U8", "18", "+3V3", "S", 0.0, 0.45, True),
    ("C46", "U8", "17", "+1V8", "S", 0.0, -0.45, True),
    ("C44", "U8", "33", "+3V3", "E", 0.0, 0.50, True),
    ("C63", "U8", "42", "+3V3", "N", 0.0, 0.60, True),
    # 1,8-V-LDO U5 (XC6206: 1 GND, 2 OUT, 3 IN)
    ("C17", "U5", "2", "+1V8", "A", 0.0, 0.0, True),
    ("C16", "U5", "3", "+3V3", "A", 0.0, 0.0, True),
    # Kleine ICs
    ("C60", "U10", "5", "+3V3", "A", 0.0, 0.0, True),
    ("C64", "U12", "5", "+5V", "A", 0.0, 0.0, True),
    ("C21", "D3", "1", "+5V", "A", 0.0, 0.0, True),
]


def main():
    b = pcbnew.LoadBoard(PCB)
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    eb = b.GetBoardEdgesBoundingBox()
    BW, BH = mm(eb.GetRight()), mm(eb.GetBottom())

    def pad(ref, key):
        return next(p for p in fps[ref].Pads() if p.GetNumber() == key or p.GetNetname() == key)

    def P(p):
        return mm(p.GetPosition().x), mm(p.GetPosition().y)

    def half(p, u):
        bb = p.GetBoundingBox()
        return mm(bb.GetWidth()) / 2 if u[0] else mm(bb.GetHeight()) / 2

    def crt(f):
        c = f.GetCourtyard(pcbnew.F_CrtYd)
        bb = c.BBox() if c.OutlineCount() else f.GetBoundingBox(False)
        return mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())

    def over(a, c):
        return a[0] < c[2] - 0.01 and a[2] > c[0] + 0.01 and a[1] < c[3] - 0.01 and a[3] > c[1] + 0.01

    moved = set()
    plan = []
    for ref, ic, pin, net, d, extra, shift, gvia in ENTRIES:
        fp = fps[ref]
        pp = pad(ic, pin)
        px, py = P(pp)
        if d == "A":
            cx, cy = mm(fps[ic].GetPosition().x), mm(fps[ic].GetPosition().y)
            dx, dy = px - cx, py - cy
            u = (1 if dx > 0 else -1, 0) if abs(dx) >= abs(dy) else (0, 1 if dy > 0 else -1)
        else:
            u = DIRS[d]
        perp = (0, 1) if u[0] else (1, 0)      # quer: unten bzw. rechts positiv
        edge = (px + u[0] * half(pp, u), py + u[1] * half(pp, u))
        best = None
        for rot in (0, 90, 180, 270):
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(V(0, 0))
            np_ = next(p for p in fp.Pads() if p.GetNetname() == net)
            o = next((p for p in fp.Pads() if p.GetNetname() != net), None)
            if o is None:
                continue
            vx, vy = mm(o.GetPosition().x - np_.GetPosition().x), mm(o.GetPosition().y - np_.GetPosition().y)
            score = vx * u[0] + vy * u[1]
            if best is None or score > best[0]:
                best = (score, rot)
        fp.SetOrientationDegrees(best[1])
        fp.SetPosition(V(0, 0))
        np_ = next(p for p in fp.Pads() if p.GetNetname() == net)
        off = P(np_)
        h = half(np_, u)
        gap = 0.3
        while True:
            dist = gap + extra + h
            tx = edge[0] + u[0] * dist + perp[0] * shift
            ty = edge[1] + u[1] * dist + perp[1] * shift
            fp.SetPosition(V(tx - off[0], ty - off[1]))
            box = crt(fp)
            clash = over(box, crt(fps[ic])) or any(over(box, crt(fps[m])) for m in moved)
            if not clash or gap > 2.0:
                break
            gap += 0.05
        moved.add(ref)
        plan.append((ref, ic, pin, net, u, extra, gvia))

    # Kleinteile im Weg ausweichen lassen
    evicted = 0
    for r in sorted(moved):
        for o, f in list(fps.items()):
            if o == r or o in moved or not over(crt(fps[r]), crt(f)):
                continue
            if len(f.Pads()) > 4 or o[0] in "UJHXY" or o.startswith("SW"):
                print("  blockiert durch", o, "bei", r)
                continue
            x0, y0 = mm(f.GetPosition().x), mm(f.GetPosition().y)
            done = False
            for k in range(1, 60):
                for a, c in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                    f.SetPosition(V(x0 + k * 0.25 * a, y0 + k * 0.25 * c))
                    box = crt(f)
                    if box[0] < 0.5 or box[1] < 0.5 or box[2] > BW - 0.5 or box[3] > BH - 0.5:
                        continue
                    if not any(over(box, crt(g)) for q, g in fps.items() if q != o):
                        done = True
                        break
                if done:
                    break
            if done:
                evicted += 1
            else:
                f.SetPosition(V(x0, y0))
                print("  kein Platz zum Ausweichen für", o)

    # Bahnen und Vias
    pads_all = [p for f in fps.values() for p in f.Pads()]
    vias_all = [(mm(t.GetPosition().x), mm(t.GetPosition().y)) for t in b.GetTracks() if t.GetClass() == "PCB_VIA"]

    def via_free(x, y):
        for p in pads_all:
            if p.GetNetname() == "GND" and p.HitTest(V(x, y), pcbnew.FromMM(0.1)):
                continue
            if p.GetNetname() != "GND" and p.HitTest(V(x, y), pcbnew.FromMM(0.275 + 0.2)):
                return False
        if any(math.hypot(x - vx, y - vy) < 0.95 for vx, vy in vias_all):
            return False
        return 0.8 < x < BW - 0.8 and 0.8 < y < BH - 0.8

    tracks, vias = [], []
    for ref, ic, pin, net, u, extra, gvia in plan:
        fp = fps[ref]
        px, py = P(pad(ic, pin))
        cx, cy = P(next(p for p in fp.Pads() if p.GetNetname() == net))
        w = 0.5 if net == "BUCK_SW" else (0.3 if net in ("+5V", "+3V3", "VUSB", "+1V8") else 0.2)
        if extra == 0.0:
            mid = (cx, py) if u[0] else (px, cy)
            tracks.append((net, [(px, py), mid, (cx, cy)], w))
        if gvia:
            gp = next((p for p in fp.Pads() if p.GetNetname() == "GND"), None)
            if gp is None:
                continue
            gx, gy = P(gp)
            hv = half(gp, u)
            perp = (0, 1) if u[0] else (1, 0)
            cands = []
            for k in (0.45, 0.7, 1.0):
                cands.append((gx + u[0] * (hv + k), gy + u[1] * (hv + k)))
            for s in (0.75, -0.75, 1.1, -1.1):
                cands.append((gx + perp[0] * s, gy + perp[1] * s))
            for vx, vy in cands:
                if via_free(vx, vy):
                    tracks.append(("GND", [(gx, gy), (vx, vy)], 0.3))
                    vias.append(("GND", vx, vy))
                    vias_all.append((vx, vy))
                    break
            else:
                print("  kein Via-Platz an", ref)
    # GND-Pin 2 von U3: Via unter dem Gehäuse (zwischen den Pinreihen)
    gx, gy = P(pad("U3", "2"))
    ux, uy = mm(fps["U3"].GetPosition().x), mm(fps["U3"].GetPosition().y)
    tracks.append(("GND", [(gx, gy), (ux, uy)], 0.3))
    vias.append(("GND", ux, uy))

    for r in sorted(moved):
        for o, f in fps.items():
            if o != r and over(crt(fps[r]), crt(f)) and (o not in moved or o > r):
                print(f"  Überlappung {r} / {o}")
    for net, pts, w in tracks:
        ni = b.FindNet(net)
        for a, c in zip(pts, pts[1:]):
            if math.dist(a, c) < 1e-4:
                continue
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(pcbnew.F_Cu)
            t.SetNet(ni); t.SetLocked(True)
            b.Add(t)
    for net, x, y in vias:
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(V(x, y)); v.SetWidth(pcbnew.FromMM(0.55)); v.SetDrill(pcbnew.FromMM(0.3))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(b.FindNet(net)); v.SetLocked(True)
        v.SetFrontTentingMode(pcbnew.TENTING_MODE_TENTED); v.SetBackTentingMode(pcbnew.TENTING_MODE_TENTED)
        b.Add(v)
    b.Save(PCB)
    print(f"place_fix: {len(ENTRIES)} Bauteile gesetzt, {evicted} ausgewichen, {len(vias)} GND-Vias")


if __name__ == "__main__":
    main()
