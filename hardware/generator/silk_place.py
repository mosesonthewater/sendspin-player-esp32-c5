"""Setzt die Referenzbezeichner (Bestückungsdruck) überlappungsfrei.

Je Bauteil werden mehrere Lagen rund um das Bauteil probiert (aktuelle Lage, oben, unten, rechts,
links, dann weiter außen); Hindernisse sind Pads (+ Lötstopp-Rand), Druckgrafik anderer Bauteile,
schon gesetzte Bezeichner, Löcher und der Platinenrand. Findet sich kein Platz, wird der Bezeichner
ausgeblendet (in BOM/CPL und in der Bestückungsansicht bleibt er erhalten).

   python.exe silk_place.py
"""
import os

import pcbnew

PCB = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sendspin-Player.kicad_pcb"))
TEXT_H, TEXT_T = 0.8, 0.15        # mm (Strich >= 0,15 mm)
PAD_GAP, SILK_GAP, EDGE = 0.12, 0.1, 0.4


def mm(v):
    return v / 1e6


def rect(bb, grow=0.0):
    return (mm(bb.GetLeft()) - grow, mm(bb.GetTop()) - grow, mm(bb.GetRight()) + grow, mm(bb.GetBottom()) + grow)


def hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def main():
    board = pcbnew.LoadBoard(PCB)
    eb = board.GetBoardEdgesBoundingBox()
    W, H = mm(eb.GetRight()), mm(eb.GetBottom())
    pads, silk = [], []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Cu) or p.IsOnLayer(pcbnew.F_Mask) or p.GetDrillSize().x > 0:
                pads.append((ref, rect(p.GetBoundingBox(), PAD_GAP)))
        for g in fp.GraphicalItems():
            if g.GetLayer() == pcbnew.F_SilkS and g.GetClass() != "PCB_FIELD":
                silk.append((ref, rect(g.GetBoundingBox(), SILK_GAP)))
    placed = []
    moved = hidden = 0
    # Platinen-Beschriftungen (z. B. "USB-C 5V") zuerst: nächstgelegene freie Stelle im Umkreis von 8 mm
    offs = sorted(((dx * 0.25, dy * 0.25) for dx in range(-32, 33) for dy in range(-32, 33)),
                  key=lambda o: o[0] ** 2 + o[1] ** 2)
    for d in board.GetDrawings():
        if d.GetClass() != "PCB_TEXT" or d.GetLayer() != pcbnew.F_SilkS:
            continue
        x, y = mm(d.GetPosition().x), mm(d.GetPosition().y)
        a0 = d.GetTextAngleDegrees()
        for ang, dx, dy in [(a0, *o) for o in offs] + [(a0 + 90, *o) for o in offs]:   # erst waagrecht, dann gedreht
            d.SetTextAngleDegrees(ang)
            d.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x + dx), pcbnew.FromMM(y + dy)))
            r = rect(d.GetBoundingBox(), 0.02)
            if r[0] < EDGE or r[1] < EDGE or r[2] > W - EDGE or r[3] > H - EDGE:
                continue
            if any(hit(r, q) for _, q in pads) or any(hit(r, q) for _, q in silk) or any(hit(r, q) for q in placed):
                continue
            placed.append(r)
            print(f"Beschriftung '{d.GetText()}' um ({dx:+.2f}, {dy:+.2f}) mm verschoben, {ang:.0f}°")
            break
        else:
            d.SetTextAngleDegrees(a0)
            d.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
            print(f"Beschriftung '{d.GetText()}': kein freier Platz, bleibt")
    fps = sorted(board.GetFootprints(), key=lambda f: -mm(f.GetCourtyard(pcbnew.F_CrtYd).BBox().GetArea())
                 if f.GetCourtyard(pcbnew.F_CrtYd).OutlineCount() else 0)
    for fp in fps:
        ref = fp.GetReference()
        f = fp.Reference()
        if ref[:1] == "H" and ref[1:].isdigit():          # Befestigungslöcher ohne Bezeichner
            continue
        f.SetVisible(True)
        f.SetLayer(pcbnew.F_SilkS)
        f.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(TEXT_H), pcbnew.FromMM(TEXT_H)))
        f.SetTextThickness(pcbnew.FromMM(TEXT_T))
        f.SetTextAngleDegrees(0)
        f.SetKeepUpright(True)
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        bb = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
        x0, y0, x1, y1 = rect(bb)
        cx, cyy = (x0 + x1) / 2, (y0 + y1) / 2
        tw = mm(f.GetBoundingBox().GetWidth()) / 2 + 0.05
        th = TEXT_H / 2 + 0.1
        cand = [(mm(f.GetPosition().x), mm(f.GetPosition().y))]
        for d in (0.0, 0.4, 0.9):
            cand += [(cx, y0 - th - d), (cx, y1 + th + d), (x1 + tw + d, cyy), (x0 - tw - d, cyy),
                     (x0 + tw, y0 - th - d), (x1 - tw, y0 - th - d), (x0 + tw, y1 + th + d), (x1 - tw, y1 + th + d)]
        ok = None
        for px, py in cand:
            f.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
            r = rect(f.GetBoundingBox(), 0.02)
            if r[0] < EDGE or r[1] < EDGE or r[2] > W - EDGE or r[3] > H - EDGE:
                continue
            if any(hit(r, q) for _, q in pads) or any(hit(r, q) for _, q in silk) or any(hit(r, q) for q in placed):
                continue
            ok = r
            break
        if ok:
            placed.append(ok)
            moved += 1
        else:
            f.SetVisible(False)
            hidden += 1
    board.Save(PCB)
    print(f"Bezeichner gesetzt: {moved}, ausgeblendet (kein Platz): {hidden}")


if __name__ == "__main__":
    main()
