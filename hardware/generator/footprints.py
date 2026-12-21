"""Erzeugt die Projekt-Footprints in ../Sendspin.pretty und die fp-lib-table.

Aufruf:  python footprints.py

Koordinaten in mm, KiCad-Konvention (y nach unten), Ursprung jeweils auf Pin 1.
Alle drei Teile haben ihre Vorder-/Steckseite bei -y (oben).
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from kicad_writer import f, uid   # noqa: E402
from sexpr import q, ser          # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "Sendspin.pretty"))
SILK_W, FAB_W, CRT_W = 0.12, 0.10, 0.05
SILK_CLEAR = 0.2          # Abstand Bestückungsdruck zu Kupfer


def font(size=1.0, thick=0.15):
    return ["effects", ["font", ["size", f(size), f(size)], ["thickness", f(thick)]]]


def prop(name, value, x, y, layer, key, hide=False, size=1.0):
    n = ["property", q(name), q(value), ["at", f(x), f(y), "0"]]
    if hide:
        n.append(["unlocked", "yes"])
    n += [["layer", q(layer)]]
    if hide:
        n.append(["hide", "yes"])
    n += [["uuid", q(uid(key, name))], font(size)]
    return n


def line(x1, y1, x2, y2, layer, width, key):
    return ["fp_line", ["start", f(x1), f(y1)], ["end", f(x2), f(y2)],
            ["stroke", ["width", f(width)], ["type", "solid"]], ["layer", q(layer)],
            ["uuid", q(uid(key, layer, x1, y1, x2, y2))]]


def rect_lines(x0, y0, x1, y1, layer, width, key):
    return [line(x0, y0, x1, y0, layer, width, key), line(x1, y0, x1, y1, layer, width, key),
            line(x1, y1, x0, y1, layer, width, key), line(x0, y1, x0, y0, layer, width, key)]


def text(s, x, y, layer, key, size=1.0):
    return ["fp_text", "user", q(s), ["at", f(x), f(y), "0"], ["layer", q(layer)],
            ["uuid", q(uid(key, "txt", s, x, y))], font(size, 0.15 * size)]


def pad(num, x, y, size, drill, shape="circle", npth=False, key=""):
    if npth:
        return ["pad", q(""), "np_thru_hole", "circle", ["at", f(x), f(y)], ["size", f(size), f(size)],
                ["drill", f(drill)], ["layers", q("*.Cu"), q("*.Mask")], ["uuid", q(uid(key, "npth", x, y))]]
    n = ["pad", q(num), "thru_hole", shape, ["at", f(x), f(y)], ["size", f(size), f(size)], ["drill", f(drill)],
         ["layers", q("*.Cu"), q("*.Mask")], ["remove_unused_layers", "no"]]
    if shape == "roundrect":
        n.append(["roundrect_rratio", "0.25"])
    n.append(["uuid", q(uid(key, "pad", num, x, y))])
    return n


def clipped_silk(x1, y1, x2, y2, pads, key):
    """Bestückungsdrucklinie, die um Pads herum unterbrochen wird."""
    L = math.hypot(x2 - x1, y2 - y1)
    if L == 0:
        return []
    dx, dy = (x2 - x1) / L, (y2 - y1) / L
    cuts = []
    for (px, py, r) in pads:
        r = r + SILK_CLEAR + SILK_W / 2
        t = (px - x1) * dx + (py - y1) * dy
        d2 = (px - x1 - t * dx) ** 2 + (py - y1 - t * dy) ** 2
        if d2 < r * r:
            h = math.sqrt(r * r - d2)
            cuts.append((t - h, t + h))
    cuts.sort()
    segs, cur = [], 0.0
    for a, b in cuts:
        if a > cur:
            segs.append((cur, min(a, L)))
        cur = max(cur, b)
    if cur < L:
        segs.append((cur, L))
    out = []
    for a, b in segs:
        if b - a > 0.3:
            out.append(line(x1 + a * dx, y1 + a * dy, x1 + b * dx, y1 + b * dy, "F.SilkS", SILK_W, key))
    return out


def build(name, descr, tags, datasheet, pads, body, front_label=True, pin1_mark=None, notes=()):
    """pads: dicts(num, x, y, size, drill, npth?, shape?); body: (x0, y0, x1, y1)."""
    key = "fp/" + name
    x0, y0, x1, y1 = body
    items = []
    # Fab: Gehäuse + Vorderkante
    items += rect_lines(x0, y0, x1, y1, "F.Fab", FAB_W, key)
    if front_label:
        items.append(text("Steckseite", (x0 + x1) / 2, y0 + 1.2, "F.Fab", key, 0.8))
    items.append(text("${REFERENCE}", (x0 + x1) / 2, (y0 + y1) / 2, "F.Fab", key, 1.0))
    for i, n in enumerate(notes):
        items.append(text(n, (x0 + x1) / 2, (y0 + y1) / 2 + 1.6 * (i + 1), "F.Fab", key, 0.7))
    # Silk: Gehäuse 0,11 mm außen, an Pads unterbrochen
    o = 0.11
    padc = [(p["x"], p["y"], p["size"] / 2) for p in pads]
    sx0, sy0, sx1, sy1 = x0 - o, y0 - o, x1 + o, y1 + o
    for (a, b, c, d) in ((sx0, sy0, sx1, sy0), (sx1, sy0, sx1, sy1), (sx1, sy1, sx0, sy1), (sx0, sy1, sx0, sy0)):
        items += clipped_silk(a, b, c, d, padc, key)
    if pin1_mark:
        mx, my, direction = pin1_mark     # Dreieck außerhalb des Gehäuses, zeigt auf Pin 1
        s = 0.6
        if direction == "down":
            pts = [(mx - s, my - s), (mx + s, my - s), (mx, my)]
        elif direction == "up":
            pts = [(mx - s, my + s), (mx + s, my + s), (mx, my)]
        else:
            pts = [(mx - s, my - s), (mx - s, my + s), (mx, my)]
        for i in range(3):
            (ax, ay), (bx, by) = pts[i], pts[(i + 1) % 3]
            items.append(line(ax, ay, bx, by, "F.SilkS", SILK_W, key))
    # Courtyard: Gehäuse ∪ Pads, +0,5 mm (THT-Steckverbinder)
    cx0 = min([x0] + [p["x"] - p["size"] / 2 for p in pads]) - 0.5
    cy0 = min([y0] + [p["y"] - p["size"] / 2 for p in pads]) - 0.5
    cx1 = max([x1] + [p["x"] + p["size"] / 2 for p in pads]) + 0.5
    cy1 = max([y1] + [p["y"] + p["size"] / 2 for p in pads]) + 0.5
    r2 = lambda v: round(v / 0.05) * 0.05
    items += rect_lines(r2(cx0), r2(cy0), r2(cx1), r2(cy1), "F.CrtYd", CRT_W, key)
    padnodes = [pad(p["num"], p["x"], p["y"], p["size"], p["drill"], p.get("shape", "circle"), p.get("npth", False), key)
                for p in pads]
    fp = ["footprint", q(name), ["version", "20260206"], ["generator", q("pcbnew")], ["generator_version", q("10.0")],
          ["layer", q("F.Cu")], ["descr", q(descr)], ["tags", q(tags)],
          prop("Reference", "REF**", (x0 + x1) / 2, r2(cy0) - 1.2, "F.SilkS", key),
          prop("Value", name, (x0 + x1) / 2, r2(cy1) + 1.2, "F.Fab", key),
          prop("Datasheet", datasheet, 0, 0, "F.Fab", key, hide=True, size=1.27),
          prop("Description", descr, 0, 0, "F.Fab", key, hide=True, size=1.27),
          ["attr", "through_hole"], ["duplicate_pad_numbers_are_jumpers", "no"]] + items + padnodes + [
          ["embedded_fonts", "no"],
          ["model", q("${KIPRJMOD}/Sendspin.3dshapes/" + name + ".wrl"), ["offset", ["xyz", "0", "0", "0"]],
           ["scale", ["xyz", "1", "1", "1"]], ["rotate", ["xyz", "0", "0", "0"]]]]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".kicad_mod"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(ser(fp) + "\n")
    return name


# ---------------------------------------------------------------- HanRun HY931147C
# Lochbild laut HanRun-Datenblatt (Bauteilseite). Bezugsachse = Mitte der beiden Ø3,25-Zapfen.
# Achsenkoordinaten (Steckseite oben): Signalreihen 6,35 / 8,89 hinter der Achse, Raster 2,54,
# Reihen um 1,27 versetzt (Pin 5 bei +0,635, Pin 6 bei -0,635). Schirm Ø1,63 bei ±7,745 / +3,05.
# LED-Pins Ø1,02 bei -4,08 (Maß »E«; die Zeichnung ist hier nicht maßstäblich),
# Abstand außen 13,25, Paare 2,54. Vorderkante 10,92 vor der Achse, Tiefe 21,6, Breite 16,0.
def hy931147c():
    P1 = (5.715, 8.89)                         # Pin 1 in Achsenkoordinaten -> Ursprung

    def at(x, y):
        return round(x - P1[0], 4), round(y - P1[1], 4)
    pads = []
    odd = {1: 5.715, 3: 3.175, 5: 0.635, 7: -1.905, 9: -4.445}
    even = {2: 4.445, 4: 1.905, 6: -0.635, 8: -3.175, 10: -5.715}
    for n, x in odd.items():
        px, py = at(x, 8.89)
        pads.append(dict(num=str(n), x=px, y=py, size=1.5, drill=0.89, shape="roundrect" if n == 1 else "circle"))
    for n, x in even.items():
        px, py = at(x, 6.35)
        pads.append(dict(num=str(n), x=px, y=py, size=1.5, drill=0.89))
    for n, x in {11: 6.625, 12: 4.085, 13: -4.085, 14: -6.625}.items():
        px, py = at(x, -4.08)
        pads.append(dict(num=str(n), x=px, y=py, size=1.6, drill=1.02))
    for x in (7.745, -7.745):
        px, py = at(x, 3.05)
        pads.append(dict(num="SH", x=px, y=py, size=2.5, drill=1.63))
    for x in (5.715, -5.715):
        px, py = at(x, 0.0)
        pads.append(dict(num="", x=px, y=py, size=3.25, drill=3.25, npth=True))
    bx0, by0 = at(-8.0, -10.92)
    bx1, by1 = at(8.0, -10.92 + 21.6)
    return build("HanRun_HY931147C",
                 "RJ45 mit Übertrager 10/100 und PoE-Gleichrichter, 2 LEDs, THT, HanRun HY931147C (LCSC C91754)",
                 "RJ45 magjack PoE HanRun", "https://www.lcsc.com/product-detail/C91754.html",
                 pads, (bx0, by0, bx1, by1), pin1_mark=(0.0, by1 + 0.25, "up"))


# ---------------------------------------------------------------- SDAPO DP9700
# Datenblatt: Pins 1-6 und 7-10 im Raster 2,54, 30,48 zwischen Pin 6 und Pin 7, Bohrung 1,1.
# Gehäuse 56 lang, Pin 1 1,8 vom linken Ende; Querschnitt 19 breit (Pins 8,5 von einer Seite), 14 hoch.
# Da die Einbaulage der 8,5-mm-Seite aus dem Datenblatt nicht eindeutig hervorgeht, ist der
# Freiraum beidseitig 10,5 mm breit angelegt.
def dp9700():
    xs = [0, 2.54, 5.08, 7.62, 10.16, 12.7, 43.18, 45.72, 48.26, 50.8]
    pads = [dict(num=str(i + 1), x=x, y=0.0, size=1.9, drill=1.1, shape="roundrect" if i == 0 else "circle")
            for i, x in enumerate(xs)]
    return build("SDAPO_DP9700_SIP10",
                 "PoE-PD-Modul SDAPO DP9700, 802.3af, isoliert, SIP-10, 56 x 19 x 14 mm (LCSC C5380091)",
                 "PoE PD module SIP SDAPO DP9700", "https://www.lcsc.com/product-detail/C5380091.html",
                 pads, (-1.8, -10.5, 54.2, 10.5), front_label=False, pin1_mark=(-2.6, 0.0, "right"),
                 notes=("Modul 14 mm hoch", "Freiraum beidseitig 10,5 mm (Einbaulage)"))


# ---------------------------------------------------------------- Toshiba TOTX1350(F)
# Datenblatt »Package Outline«: Gehäuse 13 breit, 13,5 tief, 8,5 hoch. Signalpins 1-3 im Raster
# 2,54, mittig; Befestigungspins 4/5 im Abstand 10,4, 4,2 näher zur Steckseite; Signalreihe
# 10,8 hinter der Steckseite. Pinfolge in der Draufsicht (Steckseite oben): 1 links, 3 rechts
# (aus der Unteransicht in Projektionsmethode 3 gespiegelt). Pin 3 = Anode, Pin 2 = Kathode.
# Hinweis: Alternativer Footprint zur Dokumentation (nicht in Rev. A verwendet).
def totx1350():
    pads = [dict(num="1", x=0.0, y=0.0, size=1.5, drill=0.8, shape="roundrect"),
            dict(num="2", x=2.54, y=0.0, size=1.5, drill=0.8),
            dict(num="3", x=5.08, y=0.0, size=1.5, drill=0.8),
            dict(num="5", x=2.54 - 5.2, y=-4.2, size=1.8, drill=1.0),
            dict(num="4", x=2.54 + 5.2, y=-4.2, size=1.8, drill=1.0)]
    return build("Toshiba_TOTX1350",
                 "Toslink-Sender Toshiba TOTX1350(F), JIS F05, THT, 13 x 13,5 x 8,5 mm",
                 "Toslink optical SPDIF transmitter Toshiba TOTX1350",
                 "https://toshiba.semicon-storage.com/eu/semiconductor/product/optoelectronics/detail.TOTX1350(F).html",
                 pads, (2.54 - 6.5, -10.8, 2.54 + 6.5, 2.7), pin1_mark=(0.0, 2.7 + 0.35, "up"))


# ---------------------------------------------------------------- DLT2180 (Toslink-Sender mit Treiber)
# Maßzeichnung des Händlers (DLT1180/DLT2180, gleiches Gehäuse): Gehäuse 9,7 breit (11,5 mit Rasthaken),
# 13,6 tief. Pinreihe 2,54, mittig; Pin 1 GND, 2 Vcc, 3 Vin, von vorn gesehen 3-2-1, in der Draufsicht
# (Steckseite oben) also 1 links. Rasthaken im Abstand 7,62, 3,75 vor der Pinreihe; Gehäusefront 8,45,
# Nasenspitze 10,75 vor der Pinreihe, Rückseite 2,85 dahinter. Bohrung 0,8 laut Händler-Lochbild,
# Rasthaken als NPTH 1,8. Ursprung = Pin 1.
def dlt2180():
    pads = [dict(num="1", x=0.0, y=0.0, size=1.4, drill=0.8, shape="roundrect"),
            dict(num="2", x=2.54, y=0.0, size=1.4, drill=0.8),
            dict(num="3", x=5.08, y=0.0, size=1.4, drill=0.8),
            dict(num="", x=2.54 - 3.81, y=-3.75, size=1.8, drill=1.8, npth=True),
            dict(num="", x=2.54 + 3.81, y=-3.75, size=1.8, drill=1.8, npth=True)]
    return build("DLT2180",
                 "Toslink-Sender DLT2180 (LED 650 nm + Treiber, 2,7-5,5 V, TTL, 25 Mb/s), JIS F05, THT, 9,7 x 13,6 mm",
                 "Toslink optical SPDIF transmitter DLT2180 DLT1180",
                 "",
                 pads, (2.54 - 4.85, -10.75, 2.54 + 4.85, 2.85), pin1_mark=(0.0, 2.85 + 0.35, "up"),
                 notes=("Nase bis Kante",))


if __name__ == "__main__":
    # Hilfsfunktionen für nicht verwendete Footprints bleiben unaufgerufen.
    names = [totx1350(), dlt2180()]
    with open(os.path.join(HERE, "..", "fp-lib-table"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('(fp_lib_table\n\t(version 7)\n\t(lib (name "Sendspin")(type "KiCad")(uri "${KIPRJMOD}/Sendspin.pretty")(options "")(descr "Projekt-Footprints"))\n)\n')
    print("OK:", ", ".join(names))
