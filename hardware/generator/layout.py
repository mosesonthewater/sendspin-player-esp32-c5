"""Leiterplatte anlegen: Umriss, 4 Lagen, Netzklassen, Footprints mit Netzen, Platzierung, Flächen.

Aufruf mit dem Python von KiCad:
    "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" layout.py place
Danach routing.py (FreeRouting) und finish (Flächen füllen, DRC).
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pcbnew              # noqa: E402
import design              # noqa: E402
from kicad_writer import uid   # noqa: E402
from sexpr import pins_of  # noqa: E402

HW = os.path.abspath(os.path.join(HERE, ".."))
PCB = os.path.join(HW, "Sendspin-Player.kicad_pcb")
PRO = os.path.join(HW, "Sendspin-Player.kicad_pro")
FPDIR = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "KiCad", "10.0", "share", "kicad", "footprints")
D = design.D

W, H = 88.0, 56.0          # Platinengröße in mm (Hinterkante mit allen Buchsen bei y = 0); ohne PoE 16 mm kürzer
CORNER_R = 2.0
MM = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def mm(v):
    return pcbnew.ToMM(v)


# ======================================================================== Regeln
NETCLASSES = {
    # name: (Leiterbahn, Abstand, Via-Ø, Via-Bohrung)
    "Default": (0.127, 0.127, 0.55, 0.3),
    "Power": (0.4, 0.2, 0.6, 0.3),
}
PATTERNS = {
    "Power": ["+5V", "+3V3", "VBUS", "VUSB", "BUCK_SW", "5V_ALDO", "+3.3VA", "+1V8",
              "+3V3_ETH", "+3V3_OSC", "+5V_LED"],
}
PLANE_NETS = {"GND": pcbnew.In1_Cu, "+3V3": pcbnew.In2_Cu}


def write_project_rules():
    with open(PRO, encoding="utf-8") as fh:
        pro = json.load(fh)
    classes = []
    for name, (tw, cl, vd, vdr) in NETCLASSES.items():
        classes.append({"name": name, "clearance": cl, "track_width": tw, "via_diameter": vd, "via_drill": vdr,
                        "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2,
                        "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12,
                        "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                        "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647 if name == "Default" else 0})
    pro["net_settings"] = {
        "classes": classes,
        "meta": {"version": 4},
        "net_colors": None,
        "netclass_assignments": None,
        "netclass_patterns": [{"netclass": c, "pattern": n} for c, nets in PATTERNS.items() for n in nets],
    }
    board = pro.setdefault("board", {})
    ds = board.setdefault("design_settings", {})
    ds["rules"] = {
        # Standard 4-Lagen-Aufbau mit Reserve
        "min_clearance": 0.127, "min_track_width": 0.09, "min_via_diameter": 0.45, "min_via_annular_width": 0.1,
        "min_through_hole_diameter": 0.2, "min_hole_to_hole": 0.254, "min_hole_clearance": 0.25,
        "min_copper_edge_clearance": 0.3, "solder_mask_to_copper_clearance": 0.0, "min_silk_clearance": 0.0,
        "min_text_height": 0.8, "min_text_thickness": 0.12, "min_connection": 0.0, "min_microvia_diameter": 0.2,
        "min_microvia_drill": 0.1, "min_groove_width": 0.0, "min_resolved_spokes": 1, "max_error": 0.005,
        "allow_blind_buried_vias": False, "allow_microvias": False, "use_height_for_length_calcs": True,
    }
    ds.setdefault("defaults", {})
    with open(PRO, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(pro, fh, indent=2)
    write_dru()


# Zusatzregel (KiCad-Regeldatei): Bohrabstand im selben Netz 0,254 mm (Projektregel oben),
# zwischen verschiedenen Netzen 0,5 mm.
DRU_TEXT = """(version 1)
(rule "Bohrabstand verschiedene Netze"
  (condition "A.Net != B.Net")
  (constraint hole_to_hole (min 0.5mm)))
"""


def write_dru():
    with open(os.path.splitext(PRO)[0] + ".kicad_dru", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(DRU_TEXT)


# ======================================================================== Netzliste
def part_pin_nets(p, with_unconnected=False):
    pins = pins_of(D.symbol(p.lib_id))
    out = {}
    for pp in pins:
        n = p.pins.get(pp["number"])
        if n is None:
            for o in pins:
                if (o["x"], o["y"]) == (pp["x"], pp["y"]) and o["number"] in p.pins:
                    n = p.pins[o["number"]]
                    break
        if n and n != "NC":
            out[pp["number"]] = n
        elif with_unconnected:
            # so benennt KiCad unbeschaltete Pins beim Übertragen aus dem Schaltplan
            name = pp["name"].replace("/", "{slash}")      # KiCad maskiert "/" in Netznamen
            tag = f"{p.ref}-{name}-Pad{pp['number']}" if name and name != "~" else f"{p.ref}-Pad{pp['number']}"
            out[pp["number"]] = f"unconnected-({tag})"
    return out


def symbol_field(p, name):
    from sexpr import prop as sprop, unq
    node = sprop(D.symbol(p.lib_id), name)
    return unq(node[2]) if node else ""


def symbol_description(p):
    return symbol_field(p, "Description")


def sheet_of(p):
    for s in D.sheets:
        if p in s["parts"]:
            return s
    return None


ROOT_UUID = uid("root", D.project)


def load_fp(fpid):
    lib, name = fpid.split(":", 1)
    path = os.path.join(HW, "Sendspin.pretty") if lib == "Sendspin" else os.path.join(FPDIR, lib + ".pretty")
    fp = pcbnew.FootprintLoad(path, name)
    if fp is None:
        raise SystemExit("Footprint nicht gefunden: " + fpid)
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


# ======================================================================== Platzierung
# feste Positionen: ref -> (x, y, Drehung). Ursprung = Footprint-Ursprung.
FIXED = {
    "H1": (3.5, 3.5, 0), "H2": (84.5, 3.5, 0), "H3": (3.5, H - 3.5, 0), "H4": (84.5, H - 3.5, 0),
    "J2": (21.44, 17.26, 180),     # RJ45 HR911105A (Ursprung Pin 1), Steckseite an y = 0, Mitte x = 17
    "J1": (34.0, 3.65, 180),       # USB-C, Öffnung nach oben
    "U11": (54.46, 10.8, 0),       # Toslink, Steckseite an y = 0
    "J3": (74.0, 8.225, 270),      # Klinke, Öffnung nach oben
    "SW1": (71.0, H - 4.0, 90), "SW2": (77.0, H - 4.0, 90),
    "U6": (44.5, 41.0, 0),         # ESP32-C5-WROOM-1U: Pins links (W5500-Seite) / rechts (Audio-Seite), U.FL oben
    # Audio-ICs fest (audio_fix.py setzt die Entkopplung relativ zu dieser Lage)
    "U9": (81.5, 24.0, 0), "U8": (69.0, 31.0, 0), "U4": (84.0, 36.0, 90), "X1": (76.0, 43.0, 0),
    "U3": (44.8, 15.8, 0),
}
# ICs: (x, y) der Mitte, Drehung wird automatisch optimiert
# Reihenfolge zählt: der ESP32 wählt seine Drehung erst, wenn W5500/SRC/DAC stehen
ICS = {"U7": (21.0, 33.0), "U5": (60.5, 44.5), "U10": (59.5, 17.5),
       "D3": (4.6, 44.0)}
# Bereiche für die Kleinteile je Schaltplangruppe (x0, y0, x1, y1)
YB = H - 1.0
R_PWR = (26.4, 9.2, 49.0, 26.6)
R_ETH = (14.0, 21.6, 35.6, YB)
R_MCU = (33.0, 25.0, 59.0, YB)
R_AUD = (56.5, 14.6, 87.6, YB)
R_LEFT = (0.5, 22.5, 14.0, YB)
REGIONS = {"usb": (26.4, 0.4, 49.9, 26.8), "buck": (26.4, 0.4, 49.9, 26.8),
           "aldo": R_AUD, "ldo18": R_AUD, "mcu": R_MCU, "io": (33.0, 21.0, 63.0, YB),
           "led": R_LEFT, "tp": R_LEFT, "w5500": R_ETH, "phy": (8.0, 21.6, 35.6, YB),
           "clk": R_AUD, "src": R_AUD, "dac": R_AUD, "out": (62.0, 13.0, 87.6, 32.0), "tos": (48.5, 12.0, 69.0, 32.0)}
# Kein Sperrkorridor; die Hilfsfunktionen prüfen eine leere Liste.
POE_CORRIDOR = []
# F.Cu unter dem USB-C-Steckergehäuse vor der Pinreihe freihalten (Metallgehäuse liegt auf)
USB_BODY = [(30.95, 0.3), (37.05, 0.3), (37.05, 6.92), (30.95, 6.92)]


class Placer:
    def __init__(self, board):
        self.b = board
        self.boxes = {}          # ref -> (x0, y0, x1, y1)

    @staticmethod
    def crt(fp):
        xs, ys = [], []
        for it in fp.GraphicalItems():
            if it.GetLayer() == pcbnew.F_CrtYd:
                bb = it.GetBoundingBox()
                xs += [mm(bb.GetLeft()), mm(bb.GetRight())]
                ys += [mm(bb.GetTop()), mm(bb.GetBottom())]
        if not xs:
            bb = fp.GetBoundingBox(False)
            return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
        return (min(xs), min(ys), max(xs), max(ys))

    def free(self, box, ref, region=None, gap=0.5):
        x0, y0, x1, y1 = box
        if x0 < 0.4 or y0 < -1.0 or x1 > W - 0.4 or y1 > H - 0.4:
            return False
        if region and not (x0 >= region[0] - 1e-6 and y0 >= region[1] - 1e-6 and x1 <= region[2] + 1e-6 and y1 <= region[3] + 1e-6):
            return False
        if poly_hits_box(POE_CORRIDOR, box) and ref not in ("PS1",):
            return False
        for r, b in self.boxes.items():
            if r == ref:
                continue
            if x0 < b[2] + gap and x1 > b[0] - gap and y0 < b[3] + gap and y1 > b[1] - gap:
                return False
        return True

    def put(self, fp, x, y, rot):
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(V(x, y))
        self.boxes[fp.GetReference()] = self.crt(fp)


def poly_hits_box(poly, box):
    if not poly:
        return False
    x0, y0, x1, y1 = box
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    if x1 < min(xs) or x0 > max(xs) or y1 < min(ys) or y0 > max(ys):
        return False
    # grob: Rechteck gegen Polygon über Stichpunkte prüfen
    pts = [(x0 + (x1 - x0) * i / 4, y0 + (y1 - y0) * j / 4) for i in range(5) for j in range(5)]
    return any(point_in_poly(px, py, poly) for px, py in pts)


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def pad_pos(pad):
    p = pad.GetPosition()
    return mm(p.x), mm(p.y)


def build(board):
    nets = {}
    parts = D.all_parts()
    for p in parts:
        for n in part_pin_nets(p, True).values():
            if n not in nets:
                ni = pcbnew.NETINFO_ITEM(board, n)
                board.Add(ni)
                nets[n] = ni
    fps = {}
    for p in parts:
        fp = load_fp(p.footprint)
        fp.SetReference(p.ref)
        fp.SetValue(p.value)
        s = sheet_of(p)
        if s:
            suuid = uid("sheet", s["name"])
            path = f"/{ROOT_UUID}/{suuid}"
            fp.SetPath(pcbnew.KIID_PATH(f"/{suuid}/{uid('sym', p.ref, path)}"))
            fp.SetSheetname(s["name"])
            fp.SetSheetfile(s["file"])
        else:
            fp.SetPath(pcbnew.KIID_PATH(f"/{uid('sym', p.ref, '/' + ROOT_UUID)}"))
            fp.SetSheetname("")
            fp.SetSheetfile(D.project + ".kicad_sch")
        if p.lcsc:
            fp.SetField("LCSC", p.lcsc)
        if p.mpn:
            fp.SetField("MPN", p.mpn)
        from sexpr import findall as sfindall, unq as sunq
        done = {}
        for node in sfindall(D.symbol(p.lib_id), "property"):
            k = sunq(node[1])
            if k in ("Reference", "Value", "Footprint") or k.startswith("ki_"):
                continue
            name = k if k not in done else f"{k}_{done[k]}"     # KiCad benennt doppelte Felder so um
            done[k] = done.get(k, 0) + 1
            fp.SetField(name, sunq(node[2]))
        for k, v in p.fields.items():
            fp.SetField(k, v)
        if p.dnp:
            fp.SetDNP(True)
        fp.SetExcludedFromBOM(not p.in_bom)
        for fld in fp.GetFields():              # nur Referenz im Bestückungsdruck, Rest unsichtbar
            if fld.GetName() not in ("Reference", "Value"):
                fld.SetVisible(False)
        pn = part_pin_nets(p, True)
        for pad in fp.Pads():
            n = pn.get(pad.GetNumber())
            if n:
                pad.SetNet(nets[n])
        # Bestückungsdruck-Referenz kleiner
        ref = fp.Reference()
        ref.SetTextSize(V(0.8, 0.8))
        ref.SetTextThickness(MM(0.12))
        board.Add(fp)
        fps[p.ref] = (p, fp)
    return nets, fps


def net_cost(fp, placed_pads_by_net, skip=("GND", "+3V3")):
    cost = 0.0
    for pad in fp.Pads():
        n = pad.GetNetname()
        if not n or n in skip or n not in placed_pads_by_net:
            continue
        x, y = pad_pos(pad)
        others = placed_pads_by_net[n]
        cx = sum(o[0] for o in others) / len(others)
        cy = sum(o[1] for o in others) / len(others)
        cost += math.hypot(x - cx, y - cy)
    return cost


def collect_pads(fps, refs):
    d = {}
    for r in refs:
        for pad in fps[r][1].Pads():
            n = pad.GetNetname()
            if n:
                d.setdefault(n, []).append(pad_pos(pad))
    return d


def place_all(board, fps):
    P = Placer(board)
    placed = []
    for ref, (x, y, rot) in FIXED.items():
        P.put(fps[ref][1], x, y, rot)
        placed.append(ref)
    # ICs in Reihenfolge, Drehung nach kürzester Verbindungslänge zu bereits platzierten Teilen
    for ref, (x, y) in ICS.items():
        fp = fps[ref][1]
        best = None
        pads = collect_pads(fps, placed)
        for rot in (0, 90, 180, 270):
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(V(0, 0))
            bx = Placer.crt(fp)
            # Mitte des Courtyards auf (x, y) legen
            ox, oy = x - (bx[0] + bx[2]) / 2, y - (bx[1] + bx[3]) / 2
            fp.SetPosition(V(ox, oy))
            box = Placer.crt(fp)
            ok = P.free(box, ref)
            c = net_cost(fp, pads) + (0 if ok else 1e6)
            if best is None or c < best[0]:
                best = (c, rot, ox, oy)
        P.put(fp, best[2], best[3], best[1])
        if best[0] >= 1e6:
            print("WARNUNG: Überlappung bei", ref, P.boxes[ref])
        placed.append(ref)
    # Kleinteile: an das Pad setzen, mit dem sie verbunden sind (Pin-Seiten-Heuristik)
    rest = [p for p in D.all_parts() if p.ref not in placed]
    for _ in range(4):
        pending = []
        for p in rest:
            if not place_small(P, fps, p, placed):
                pending.append(p)
            else:
                placed.append(p.ref)
        if not pending or len(pending) == len(rest):
            rest = pending
            break
        rest = pending
    for p in rest:   # letzte Rettung: freie Stelle im Bereich suchen
        if fallback(P, fps, p):
            placed.append(p.ref)
        else:
            print("NICHT PLATZIERT:", p.ref)
    return P


def anchor_pads(fps, p, placed, plane_ok):
    """Pads bereits platzierter Footprints, die ein Netz mit p teilen (bevorzugt der Gruppen-IC)."""
    mine = part_pin_nets(p)
    nets = set(mine.values())
    group_refs = [q.ref for q in D.all_parts() if q.group == p.group and q.ref in placed]
    out = []
    for r in placed:
        q, fp = fps[r]
        for pad in fp.Pads():
            n = pad.GetNetname()
            if n not in nets:
                continue
            if n == "GND":
                continue
            if n in PLANE_NETS and not plane_ok:
                continue
            pri = 0 if r in group_refs else 1
            if n in PLANE_NETS:
                pri += 2
            out.append((pri, r, pad, n))
    out.sort(key=lambda t: t[0])
    return out


def place_small(P, fps, p, placed):
    fp = fps[p.ref][1]
    region = REGIONS.get(p.group)
    for plane_ok in (False, True):
        cands = anchor_pads(fps, p, placed, plane_ok)
        if not cands:
            continue
        for pri, r, pad, n in cands[:6]:
            ax, ay = pad_pos(pad)
            afp = fps[r][1]
            ab = P.boxes[r]
            cx, cy = (ab[0] + ab[2]) / 2, (ab[1] + ab[3]) / 2
            # Richtung: von der Bauteilmitte zum Pad, auf eine Achse gerundet
            dx, dy = ax - cx, ay - cy
            if abs(dx) * (ab[3] - ab[1]) >= abs(dy) * (ab[2] - ab[0]):
                ox, oy = (1 if dx >= 0 else -1), 0
            else:
                ox, oy = 0, (1 if dy >= 0 else -1)
            # Bauteil quer zur Seite ausrichten, Pad mit gemeinsamem Netz zum IC
            for ring in range(0, 7):
                for lat in (0, 1, -1, 2, -2, 3, -3, 4, -4, 6, -6, 8, -8):
                    for rot in ((0, 180) if ox else (90, 270)):
                        fp.SetOrientationDegrees(rot)
                        fp.SetPosition(V(0, 0))
                        b = Placer.crt(fp)
                        w, h = b[2] - b[0], b[3] - b[1]
                        # Abstand vom Anker-Courtyard
                        if ox:
                            edge = ab[2] if ox > 0 else ab[0]
                            px = edge + ox * (0.2 + w / 2 + ring * 1.3)
                            py = ay + lat * 1.05
                        else:
                            edge = ab[3] if oy > 0 else ab[1]
                            py = edge + oy * (0.2 + h / 2 + ring * 1.3)
                            px = ax + lat * 1.05
                        # Mittelpunkt -> Ursprung
                        mx, my = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                        fp.SetPosition(V(px - mx, py - my))
                        # Pad mit dem gemeinsamen Netz soll zum Anker zeigen
                        my_pad = [q for q in fp.Pads() if q.GetNetname() == n]
                        if my_pad and len(fp.Pads()) == 2:
                            qx, qy = pad_pos(my_pad[0])
                            other = [q for q in fp.Pads() if q is not my_pad[0]][0]
                            sx, sy = pad_pos(other)
                            if math.hypot(qx - ax, qy - ay) > math.hypot(sx - ax, sy - ay) + 1e-6:
                                continue
                        box = Placer.crt(fp)
                        if P.free(box, p.ref, region):
                            P.boxes[p.ref] = box
                            return True
    return False


def fallback(P, fps, p):
    fp = fps[p.ref][1]
    region = REGIONS.get(p.group) or (0.5, 0.5, W - 0.5, H - 0.5)
    for rot in (0, 90):
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(V(0, 0))
        b = Placer.crt(fp)
        w, h = b[2] - b[0], b[3] - b[1]
        y = region[1]
        while y + h <= region[3]:
            x = region[0]
            while x + w <= region[2]:
                fp.SetPosition(V(x - b[0], y - b[1]))
                box = Placer.crt(fp)
                if P.free(box, p.ref, region):
                    P.boxes[p.ref] = box
                    return True
                x += 0.5
            y += 0.5
    return False


# ======================================================================== Umriss, Flächen, Texte
def outline(board):
    r = CORNER_R
    segs = [((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))]
    for (a, b) in segs:
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(*a)); s.SetEnd(V(*b))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1))
        board.Add(s)
    for (cx, cy, sx, sy) in ((r, r, 0, r), (W - r, r, W - r, 0), (W - r, H - r, W, H - r), (r, H - r, r, H)):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetCenter(V(cx, cy)); s.SetStart(V(sx, sy))
        s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1))
        board.Add(s)


def zone(board, layer, netinfo, pts, name, priority=0, clearance=0.25, thermal=True):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    if netinfo is not None:
        z.SetNetCode(netinfo.GetNetCode())
    ol = z.Outline()
    ol.NewOutline()
    for x, y in pts:
        ol.Append(MM(x), MM(y))
    z.SetZoneName(name)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(MM(clearance))
    z.SetMinThickness(MM(0.2))
    z.SetThermalReliefGap(MM(0.3))
    z.SetThermalReliefSpokeWidth(MM(0.4))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
    board.Add(z)
    return z


def keepout(board, pts, name, tracks=True, layers=None, fills=False):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    ls = pcbnew.LSET()
    for l in layers or (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
        ls.AddLayer(l)
    z.SetLayerSet(ls)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in pts:
        ol.Append(MM(x), MM(y))
    z.SetZoneName(name)
    z.SetDoNotAllowZoneFills(not fills)
    z.SetDoNotAllowTracks(tracks)
    z.SetDoNotAllowVias(tracks)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    board.Add(z)
    return z


def poe_tracks(board, nets):
    """Primärseitige PoE-Leitungen von Hand: RJ45 P9/P10 -> DP9700 VA2/VA1, 0,5 mm, im Korridor."""
    paths = {
        "POE_VN": [(11.285, 17.27), (9.8, 18.755), (9.8, 57.3), (13.0, 60.5)],          # P10 -> PS1.1
        "POE_VP": [(12.555, 19.81), (12.555, 56.0), (15.54, 58.985), (15.54, 60.5)],    # P9  -> PS1.2
    }
    for n, pts in paths.items():
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(V(*a)); t.SetEnd(V(*b))
            t.SetWidth(MM(0.5))
            t.SetLayer(pcbnew.F_Cu)
            t.SetNet(nets[n])
            t.SetLocked(True)
            board.Add(t)


def texts(board):
    def silk(s, x, y, size=1.0, layer=pcbnew.F_SilkS, bold=False):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetPosition(V(x, y))
        t.SetLayer(layer)
        t.SetTextSize(V(size, size))
        t.SetTextThickness(MM(0.15 if size <= 1 else 0.2))
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        board.Add(t)
    silk("Sendspin-Player ESP32-C5 Rev. A", 52.0, H - 1.6, 1.0, pcbnew.B_SilkS)   # rechts der Leiste J4
    silk("JLCJLCJLCJLC", W / 2, H - 3.6, 0.8, pcbnew.B_SilkS)
    silk("LAN", 17.0, 23.8, 0.8)
    silk("USB-C 5V", 34.0, 10.2, 0.8)
    silk("TOSLINK", 57.0, 1.6, 0.8)
    silk("LINE OUT", 74.0, 15.6, 0.8)
    silk("RESET", 71.0, H - 8.6, 1.0)          # über SW1 / SW2
    silk("BOOT", 77.0, H - 8.6, 1.0)


def setup_board(board):
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_SIGNAL)   # dritte Signallage
    board.SetLayerName(pcbnew.In1_Cu, "In1.Cu")
    board.SetLayerName(pcbnew.In2_Cu, "In2.Cu")
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(MM(1.6))


def cmd_place():
    write_project_rules()
    board = pcbnew.NewBoard(PCB)
    setup_board(board)
    outline(board)
    nets, fps = build(board)
    P = place_all(board, fps)
    gnd, v33 = nets["GND"], nets["+3V3"]
    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    zone(board, pcbnew.In1_Cu, gnd, full, "GND-Ebene")
    keepout(board, USB_BODY, "USB-Gehaeuse", layers=(pcbnew.F_Cu,), fills=True)
    texts(board)
    board.Save(PCB)
    # Überlappungen melden
    refs = list(P.boxes)
    bad = []
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            A, B = P.boxes[a], P.boxes[b]
            if A[0] < B[2] and A[2] > B[0] and A[1] < B[3] and A[3] > B[1]:
                bad.append((a, b))
    print(f"Platziert: {len(P.boxes)} von {len(fps)} Footprints, Überlappungen: {bad[:20]}")


def fill(board):
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())


def cmd_finish():
    """Nach dem Routing: Korridor nur noch für Flächen sperren, Außenlagen-GND, Stitching-Vias, füllen."""
    board = pcbnew.LoadBoard(PCB)
    for z in board.Zones():
        if z.GetIsRuleArea() and z.GetZoneName() == "PoE-Korridor":
            z.SetDoNotAllowTracks(False)
            z.SetDoNotAllowVias(False)
    have = {z.GetZoneName() for z in board.Zones()}
    gnd = board.FindNet("GND")
    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    if "GND-oben" not in have:
        zone(board, pcbnew.F_Cu, gnd, full, "GND-oben", priority=0, clearance=0.25)
    if "GND-unten" not in have:
        zone(board, pcbnew.B_Cu, gnd, full, "GND-unten", priority=0, clearance=0.25)
    if "GND-In2" not in have:
        zone(board, pcbnew.In2_Cu, gnd, full, "GND-In2", priority=0, clearance=0.25)
    for z in board.Zones():
        if not z.GetIsRuleArea():
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    fill(board)
    board.Save(PCB)
    print("Flächen gefüllt")


def cmd_models():
    """3D-Ersatzmodelle der Projekt-Footprints auch in die Footprints der Platine eintragen."""
    board = pcbnew.LoadBoard(PCB)
    n = 0
    from models3d import SUBSTITUTES
    base = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "KiCad", "10.0", "share", "kicad", "3dmodels")
    for fp in board.GetFootprints():
        fpid = fp.GetFPID()
        fid = str(fpid.GetLibNickname()) + ":" + str(fpid.GetLibItemName())
        if str(fpid.GetLibNickname()) == "Sendspin":
            # Footprints mit eigenem, vorhandenem Modell (z. B. Espressifs C5 mit STEP und Versatz) unverändert lassen
            here = os.path.dirname(PCB)
            if any(m.m_Filename.lower().endswith((".step", ".stp")) and
                   os.path.exists(m.m_Filename.replace("${KIPRJMOD}", here)) for m in fp.Models()):
                continue
            name = str(fpid.GetLibItemName())
        elif fid in SUBSTITUTES:
            # nur ersetzen, wenn das Bibliotheksmodell in dieser Installation fehlt
            existing = [m.m_Filename.replace("${KICAD10_3DMODEL_DIR}", base) for m in fp.Models()]
            if any(os.path.exists(e) or os.path.exists(os.path.splitext(e)[0] + ".wrl") for e in existing):
                continue
            name = SUBSTITUTES[fid]
        else:
            continue
        path = "${KIPRJMOD}/Sendspin.3dshapes/" + name + ".wrl"
        if any(m.m_Filename == path for m in fp.Models()):
            continue
        fp.Models().clear()
        m = pcbnew.FP_3DMODEL()
        m.m_Filename = path
        fp.Models().append(m)
        n += 1
    board.Save(PCB)
    print("3D-Modelle ergänzt:", n)


STITCH_D, STITCH_DRILL = 0.6, 0.3


def stitch_ok(board, zones, holes, x, y):
    """Via passt, wenn auf allen GND-Flächen der ganze Kreis (Via + Abstand) gefüllt ist
    und der Bohrabstand zu allen anderen Löchern reicht (0,5 mm zwischen verschiedenen Netzen)."""
    r = STITCH_D / 2 + 0.25 + 0.05
    pts = [(x, y)] + [(x + r * math.cos(a * math.pi / 8), y + r * math.sin(a * math.pi / 8)) for a in range(16)]
    for z in zones:
        if not all(z.HitTestFilledArea(z.GetLayer(), V(px, py), 0) for px, py in pts):
            return False
    for hx, hy, hr in holes:
        if math.hypot(hx - x, hy - y) < hr + STITCH_DRILL / 2 + 0.5 + 0.02:
            return False
    for z in board.Zones():                 # Sperrflächen ohne Vias (z. B. unter dem USB-C-Gehäuse)
        if z.GetIsRuleArea() and z.GetDoNotAllowVias() and \
                any(z.Outline().Contains(V(px, py)) for px, py in pts):
            return False
    return True


def tent_vias(board):
    """Vias abgedeckt (Lötstopp über dem Via): keine Lötstopp-Brücken zu Pads ('Tented')."""
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            t.SetFrontTentingMode(pcbnew.TENTING_MODE_TENTED)
            t.SetBackTentingMode(pcbnew.TENTING_MODE_TENTED)


def cmd_stitch(step=4.0):
    """GND-Stitching-Vias auf einem Raster dort, wo auf allen Lagen GND-Fläche liegt.
    Danach mit 'kicad-cli pcb drc --refill-zones --save-board' neu füllen."""
    board = pcbnew.LoadBoard(PCB)
    gnd = board.FindNet("GND")
    zones = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND"]
    holes = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetDrillSize().x > 0:
                holes.append((pad.GetPosition().x / 1e6, pad.GetPosition().y / 1e6,
                              max(pad.GetDrillSize().x, pad.GetDrillSize().y) / 2e6))
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            holes.append((t.GetPosition().x / 1e6, t.GetPosition().y / 1e6, t.GetDrillValue() / 2e6))
    added = 0
    y = 2.0
    while y < H - 1.5:
        x = 2.0
        while x < W - 1.5:
            if not point_in_poly(x, y, POE_CORRIDOR) and stitch_ok(board, zones, holes, x, y):
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(V(x, y))
                v.SetWidth(MM(STITCH_D))
                v.SetDrill(MM(STITCH_DRILL))
                v.SetNet(gnd)
                board.Add(v)
                holes.append((x, y, STITCH_DRILL / 2))
                added += 1
            x += step
        y += step
    tent_vias(board)
    board.Save(PCB)
    print("Stitching-Vias:", added)


def cmd_remove(ids_file):
    """Entfernt Stitching-Vias, die im DRC Verstöße erzeugen (Liste von UUIDs)."""
    board = pcbnew.LoadBoard(PCB)
    ids = set(open(ids_file, encoding="utf-8").read().split())
    n = 0
    for t in list(board.GetTracks()):
        if t.GetClass() == "PCB_VIA" and t.m_Uuid.AsString() in ids and t.GetNetname() == "GND":
            board.Remove(t)
            n += 1
    fill(board)
    board.Save(PCB)
    print("entfernt:", n)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "place"
    if cmd == "place":
        cmd_place()
    elif cmd == "finish":
        cmd_finish()
    elif cmd == "stitch":
        cmd_stitch()
    elif cmd == "models":
        cmd_models()
    elif cmd == "remove":
        cmd_remove(sys.argv[2])
