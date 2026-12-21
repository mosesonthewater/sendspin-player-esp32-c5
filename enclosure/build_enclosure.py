"""Parametrisches 3D-Druck-Gehäuse für den Sendspin-Audioplayer (ESP32-C5, Rev. A).

Merkmale:
  - Rechtshändiges 3D-Koordinatensystem abgeleitet aus hardware/Sendspin-Player.kicad_pcb:
      KiCad (kx, ky, kz) -> 3D (X = kx, Y = 56,0 - ky, Z = kz)
      Blick von vorne (Y = 0) nach hinten (Y = 56, Anschlusskante):
        Links:  RJ45 (J2) hinten, LED (D3) & J4 vorne
        Mitte:  USB-C (J1) + RP-SMA-Antennenbuchse hinten, ESP32-C5 mittig
        Rechts: Toslink (U11) + Klinke (J3) hinten, Reset/Boot (SW1/SW2) vorne
      Blick auf die Anschlusskante (von Y = 56 nach Y = 0):
        Links:  Klinke (J3) -> Toslink (U11) -> RP-SMA -> USB-C (J1) -> Rechts: RJ45 (J2)
  - Werkzeuglose Montage über zwei seitliche Schnappverschlüsse (geringe Biegedehnung für PLA);
    vier Zentrierzapfen und vier Klemmsäulen fixieren die Platine spielfrei.
  - Geschlossener Deckel gegen Staubeintrag; seitliche und bodenseitige Lüftungsschlitze.
  - RP-SMA-Durchführung (Ø 6,7 mm, 2,4 mm Wandstärke) mit innenliegender 0,8-mm-Sechskant-
    Verdrehsicherung für den Pigtail-Flansch.
  - Toslink-Durchbruch (DLT2180) mit äußerer Steckertasche und passgenauem Flanschausschnitt
    im Standard-Deckel (17,8 mm über Platine) bzw. komplett geschlossenem hohem Deckel (22,2 mm).

Optimiert für Bambu Lab P2S mit PLA (0,4-mm-Düse, 0,2-mm-Schichthöhe, komplett stützfrei).

Ausgabe in enclosure/stl/ (alle Teile druckfertig auf Z = 0 ausgerichtet):
  - gehaeuse_unten.stl
  - gehaeuse_oben.stl
  - gehaeuse_unten_ohne_lan.stl
  - gehaeuse_unten_ohne_toslink.stl
  - gehaeuse_oben_mit_j4.stl
  - led_loetlehre_d3.stl
"""
from __future__ import annotations

import math
import os
import manifold3d as m3d
import numpy as np
import trimesh
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath

# ---------------------------------------------------------------------------
# Platinenmaße & Koordinatenumrechnung (KiCad -> rechtshändiges 3D!)
# ---------------------------------------------------------------------------
PCB_W = 88.0
PCB_D = 56.0
PCB_T = 1.6
PCB_CORNER_R = 2.0


def k2w(kx: float, ky: float) -> tuple[float, float]:
    """Rechtshändige Transformation: KiCad (y nach unten) -> 3D (y nach oben/hinten)."""
    return (kx, PCB_D - ky)


# Befestigungslöcher M3 (aus Sendspin-Player.kicad_pcb -> umgerechnet)
HOLES = [
    k2w(3.50, 3.50),     # H1 (hinten links)
    k2w(84.50, 3.50),    # H2 (hinten rechts)
    k2w(3.50, 52.50),    # H3 (vorne links)
    k2w(84.50, 52.50),   # H4 (vorne rechts)
]

# Gehäuse-Maße & Toleranzen (Bambu Lab P2S, PLA)
CLR = 0.25             # Spiel Platine <-> Innenwand je Seite
WALL = 2.40            # Wandstärke (6 Perimeter bei 0,4 mm Düse)
FLOOR = 2.60           # Bodenstärke (ohne Schraubenköpfe deutlich schlanker & steifer)
STANDOFF_H = 4.00      # Freiraum unter Platine für THT-Lötpins (J2, U11, D3, J4)
INNER_TOP_Z = 14.50    # Deckel-Unterseite (1,0 mm Luft über RJ45)
LID_T = 2.20           # Deckelstärke (11 Schichten à 0,2 mm)
SPLIT_Z = 13.90        # Trennebene Unterteil <-> Deckel (RJ45-Steg liegt stabil im Deckel)
OUTER_CHAMFER = 0.60   # 45°-Fasen an Boden und Deckel (gegen Elefantenfuß + saubere Optik)

# Umlaufende Innenlippe am Deckel (führt den Deckel sauber beim Schließen)
LIP_DEPTH = 1.80
LIP_THICK = 1.05
LIP_CLR = 0.20

# Abgeleitete Außenkoordinaten
IX0, IX1 = -CLR, PCB_W + CLR
IY0, IY1 = -CLR, PCB_D + CLR
INNER_R = PCB_CORNER_R + CLR

OX0, OX1 = IX0 - WALL, IX1 + WALL         # -2.65 .. 90.65 (B = 93.30 mm)
OY0, OY1 = IY0 - WALL, IY1 + WALL         # -2.65 .. 58.65 (T = 61.30 mm)
OUTER_R = INNER_R + WALL                  # 4.65 mm

Z_FLOOR_BOT = -PCB_T - STANDOFF_H - FLOOR  # -8.20
Z_FLOOR_TOP = -PCB_T - STANDOFF_H          # -5.60
Z_PCB_BOT = -PCB_T                         # -1.60
Z_LID_TOP = INNER_TOP_Z + LID_T            # +16.70

# ---------------------------------------------------------------------------
# Handöffenbare, PLA-sichere Seiten-Schnappverschlüsse (ohne Schrauben!)
# ---------------------------------------------------------------------------
# Zwei breite Federlaschen am Deckel (links und rechts bei Y = 28 mm).
# Im geschlossenen Ruhezustand absolut spannungsfrei (0 mm³ Überlappung, kein PLA-Kriechen!).
# Beim Öffnen/Schließen Auslenkung ≈ 0,85 mm über L ≈ 13,5 mm, t = 1,65 mm -> Dehnung ≈ 1,1 %!
LATCH_CY = 28.00
LATCH_W = 14.00        # Breite der Federlasche entlang Y
LATCH_GAP = 1.05       # Abstand der Federinnenseite zur Außenwand (0,10 mm Luft über der 0,95 mm Nase)
LATCH_T = 1.65         # Federdicke (biegsam in PLA, aber robust)
LATCH_TOP_Z = 15.20    # Wurzelansatz direkt unterhalb der Deckelkante
LATCH_BOT_Z = -1.70    # Unterkante Fingerlasche (6,5 mm über Tischplatte!)
LATCH_HOOK_D = 0.90    # Rasttiefe
CATCH_Z_BOT = 1.85     # Unteres Ende der Rastnase (20°-Rastkante, sauber stützfrei druckbar)
CATCH_Z_TOP = 3.85     # Oberes Ende der 45°-Einführschräge

# ---------------------------------------------------------------------------
# Anschlüsse an der Rückwand (Y = 56.0 = KiCad y = 0!)
# ---------------------------------------------------------------------------
# J2 RJ45 HR911105A: kx=[8.98, 25.02], Z=[0, 13.5]
J2_X0, J2_X1 = 8.65, 25.35
J2_Z0, J2_Z1 = -0.20, SPLIT_Z + 0.10

# J1 USB-C HRO TYPE-C-31-M-12: kx=[29.53, 38.47], Mitte 34.00, Z=[0, 3.26]
J1_CX, J1_CZ = 34.00, 1.63
J1_IN_W, J1_IN_H, J1_IN_R = 9.70, 4.30, 1.30
J1_PK_W, J1_PK_H, J1_PK_R = 12.40, 7.60, 2.50
J1_PK_DEPTH = 1.40

# RP-SMA-Antennenbuchse (Pigtail-Durchführung):
# Lücke zwischen USB-C (38.47) und Toslink (52.15), sicher über D1 (Z_max=2.4)
ANT_CX, ANT_CZ = 45.80, 8.50
ANT_DIA = 6.70           # +0,35 mm Druckzugabe für 1/4"-36 (6,35 mm)
ANT_HEX_AF = 8.30        # Innen-Sechskant-Verdrehsicherung für den Messingflansch (AF ≈ 8 mm)
ANT_HEX_DEPTH = 0.80     # 0,8 mm tief -> 1,6 mm Restwand, noch mehr Gewinde außen frei!

# U11 Toslink DLT2180: kx=[52.15, 61.85], Mitte 57.00
# Großzügiger Durchbruch + äußere Steckertasche für dickere Toslink-Stecker (und leichte Gratreste)
U11_CX = 57.00
U11_W, U11_Z0, U11_Z1, U11_R = 11.20, -0.20, 12.60, 0.90
U11_PK_W, U11_PK_Z0, U11_PK_Z1, U11_PK_R = 12.20, -0.60, 13.20, 1.50
U11_PK_DEPTH = 1.20

# J3 3,5-mm-Klinke PJ-320D: kx=[71.10, 76.90], Mitte 74.00, Lauf-Mitte Z=2.50
J3_CX, J3_CZ = 74.00, 2.50
J3_IN_DIA = 6.60
J3_PK_DIA = 10.50
J3_PK_DEPTH = 1.30

# Bedien- & Anzeigeelemente (KiCad -> 3D umgerechnet!)
D3_X, D3_Y = k2w(4.16, 44.05)     # (4.16, 11.95) – vorne links!
D3_HOLE_DIA = 5.30
D3_CHAMFER = 0.55

# Taster-Öffnungen SW1 (Reset) & SW2 (Boot) im Deckel (deaktiviert für noch staubfreiere Optik,
# da das Gehäuse per Hand blitzschnell zu öffnen ist)
WITH_BUTTON_HOLES = False
SW1_X, SW1_Y = k2w(71.00, 52.00)  # (71.00, 4.00) – vorne rechts!
SW2_X, SW2_Y = k2w(77.00, 52.00)  # (77.00, 4.00) – vorne rechts!
SW_HOLE_DIA = 3.00
SW_CHAMFER = 0.45

# Flacher Deckel mit eng anliegender Toslink-Aussparung (1,5 mm Überstand):
#   DLT2180 Gesamthöhe 19,3 mm -> Deckel-Oberkante 17,8 mm (1,5 mm Überstand)
#   Oberer Flansch bei Z = 17,8 mm: 7,0 mm breit (X, mittig bei 57,0) × 8,0 mm tief (Y, ab 2,3 mm hinter Platinenkante)
CONTOUR_INNER_TOP_Z = 15.60
CONTOUR_LID_TOP_Z = CONTOUR_INNER_TOP_Z + LID_T  # 17,80 mm (1,5 mm Überstand!)
U11_BUB_W = 7.00 + 0.50                          # 7,50 mm außen (0,25 mm Spiel je Seite)
U11_BUB_D = 8.00 + 0.50                          # 8,50 mm außen (0,25 mm Spiel je Seite)
U11_BUB_Y1 = PCB_D - 2.30 + 0.25                 # 53,95 mm (2,3 mm ab Platinenkante - 0,25 mm Spiel)
U11_BUB_Y0 = U11_BUB_Y1 - U11_BUB_D              # 45,45 mm
U11_BUB_X0 = U11_CX - U11_BUB_W / 2.0            # 53,25 mm
U11_BUB_X1 = U11_CX + U11_BUB_W / 2.0            # 60,75 mm
U11_BUB_R = 1.00
# Innen leicht trichterförmig aufgeweitet (für die schräg nach unten breiter werdende Schraublasche!)
U11_BUB_IN_PAD_X = 1.10                          # innen 9,7 mm breit (bei Z=15,6 mm)
U11_BUB_IN_PAD_Y = 0.50                          # innen 9,5 mm tief (bei Z=15,6 mm)

# Höherer, komplett geschlossener Deckel (verdeckt den ungekürzten 19,3-mm-DLT2180 vollständig;
# passt 1:1 auf dasselbe Unterteil bei SPLIT_Z = 13,90 mm!)
TALL_INNER_TOP_Z = 20.00    # +0,7 mm Luft über 19,3 mm
TALL_LID_TOP_Z = TALL_INNER_TOP_Z + LID_T  # 22,20 mm

# Erweiterungsleiste J4 (optional): kx=[8.73, 31.59], ky=[52.33, 54.87]
J4_X0, J4_X1 = 8.40, 32.00
J4_Y1_K, J4_Y0_K = 52.00, 55.20
J4_Y0 = PCB_D - J4_Y0_K   # 0.80
J4_Y1 = PCB_D - J4_Y1_K   # 4.00

# Löt-Abstandslehre für D3 (APA106-F5 Flansch bis Kuppel ≈ 8,6 mm)
LED_TARGET_TOP_Z = 16.40
LED_BODY_H = 8.60
LED_SPACER_H = round(LED_TARGET_TOP_Z - LED_BODY_H, 2)  # 7.80 mm

# Seitliche Lüftungsschlitze (kein Staub von oben!) – beidseits neben den Verschlüssen
SIDE_VENT_YS = [10.0, 14.2, 18.4, 37.6, 41.8, 46.0]
SIDE_VENT_W = 2.10     # schmale Brücke beim Drucken -> sauber & ohne Stützen
SIDE_VENT_Z0 = 3.80
SIDE_VENT_Z1 = 11.40

SEG = 48
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stl")


# ---------------------------------------------------------------------------
# Geometrie-Helfer (manifold3d)
# ---------------------------------------------------------------------------
def cs_rounded_rect(x0: float, y0: float, x1: float, y1: float, r: float, seg: int = SEG) -> m3d.CrossSection:
    r = max(0.0, min(r, (x1 - x0) / 2.0 - 1e-4, (y1 - y0) / 2.0 - 1e-4))
    if r == 0:
        return m3d.CrossSection([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]])
    n = max(4, seg // 4)
    pts = []
    corners = [
        (x1 - r, y1 - r, 0.0, math.pi / 2),
        (x0 + r, y1 - r, math.pi / 2, math.pi),
        (x0 + r, y0 + r, math.pi, 3 * math.pi / 2),
        (x1 - r, y0 + r, 3 * math.pi / 2, 2 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(n + 1):
            a = a0 + (a1 - a0) * i / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return m3d.CrossSection([pts])


def extruded_rrect(x0, y0, x1, y1, r, z0, z1) -> m3d.Manifold:
    return m3d.Manifold.extrude(cs_rounded_rect(x0, y0, x1, y1, r), z1 - z0).translate([0, 0, z0])


def chamfered_rrect_prism(x0, y0, x1, y1, r, z0, z1, ch_bot=0.0, ch_top=0.0) -> m3d.Manifold:
    zs = [z0]
    insets = [ch_bot]
    if ch_bot > 0:
        zs.append(z0 + ch_bot)
        insets.append(0.0)
    if ch_top > 0:
        zs.append(z1 - ch_top)
        insets.append(0.0)
    zs.append(z1)
    insets.append(ch_top)

    parts = []
    for i in range(len(zs) - 1):
        za, zb = zs[i], zs[i + 1]
        ia, ib = insets[i], insets[i + 1]
        if zb - za <= 1e-6:
            continue
        if abs(ia - ib) < 1e-6:
            parts.append(extruded_rrect(x0 + ia, y0 + ia, x1 - ia, y1 - ia, max(0.2, r - ia), za, zb))
        else:
            ca = cs_rounded_rect(x0 + ia, y0 + ia, x1 - ia, y1 - ia, max(0.2, r - ia))
            cb = cs_rounded_rect(x0 + ib, y0 + ib, x1 - ib, y1 - ib, max(0.2, r - ib))
            sa = m3d.Manifold.extrude(ca, 0.005).translate([0, 0, za])
            sb = m3d.Manifold.extrude(cb, 0.005).translate([0, 0, zb - 0.005])
            parts.append(m3d.Manifold.hull(sa + sb))
    res = parts[0]
    for p in parts[1:]:
        res = res + p
    return res


def cyl_z(x, y, z0, z1, r_bot, r_top=None, seg=SEG) -> m3d.Manifold:
    if r_top is None:
        r_top = r_bot
    return m3d.Manifold.cylinder(z1 - z0, r_bot, r_top, seg).translate([x, y, z0])


def cyl_y(x, z, y0, y1, r_start, r_end=None, seg=SEG) -> m3d.Manifold:
    """Zylinder entlang +Y von y0 bis y1, zentriert auf (x, z)."""
    if r_end is None:
        r_end = r_start
    return m3d.Manifold.cylinder(y1 - y0, r_start, r_end, seg).rotate([-90, 0, 0]).translate([x, y0, z])


def hex_y(x, z, y0, y1, flat_to_flat: float) -> m3d.Manifold:
    """Sechskant-Prisma entlang +Y mit horizontalen Flächen oben und unten."""
    r_corner = flat_to_flat / math.sqrt(3.0)
    pts = [(r_corner * math.cos(math.radians(60 * i)),
            r_corner * math.sin(math.radians(60 * i))) for i in range(6)]
    cs = m3d.CrossSection([pts])
    return m3d.Manifold.extrude(cs, y1 - y0).rotate([-90, 0, 0]).translate([x, y0, z])


def rrect_y(cx, cz, w, h, r, y0, y1) -> m3d.Manifold:
    """Abgerundetes Rechteck-Prisma entlang +Y von y0 bis y1."""
    cs = cs_rounded_rect(-w / 2.0, -h / 2.0, w / 2.0, h / 2.0, r)
    return m3d.Manifold.extrude(cs, y1 - y0).rotate([90, 0, 0]).translate([cx, y1, cz])


def rrect_x(cy, cz, w_y, h_z, r, x0, x1) -> m3d.Manifold:
    """Abgerundetes Rechteck-Prisma entlang +X von x0 bis x1 (für Seiten-Lüftung)."""
    cs = cs_rounded_rect(-w_y / 2.0, -h_z / 2.0, w_y / 2.0, h_z / 2.0, r)
    return m3d.Manifold.extrude(cs, x1 - x0).rotate([0, 90, 0]).rotate([90, 0, 0]).translate([x0, cy, cz])


def box(x0, y0, z0, x1, y1, z1) -> m3d.Manifold:
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def extrude_xz_profile_y(pts_xz: list[tuple[float, float]], y0: float, y1: float) -> m3d.Manifold:
    """Extrudiert ein 2D-Profil in der XZ-Ebene entlang Y (y0..y1) — ideal für Rastnasen!"""
    cs = m3d.CrossSection([pts_xz])
    # rotate([-90,0,0]): (x, y, z) -> (x, z, -y) — wir wollen x->x, y_2d->z, z_ext->y!
    # rotate([90,0,0]): (x, y, z) -> (x, -z, y) -> invertiere z durch translate auf y1!
    return m3d.Manifold.extrude(cs, y1 - y0).rotate([90, 0, 0]).translate([0, y1, 0])


def text_solid(label: str, cx: float, cy: float, z0: float, z1: float, size: float = 2.6) -> m3d.Manifold:
    """Rechtshändig lesbare 3D-Schrift auf der Deckel-Oberseite (Blick von +Z, Y nach hinten/oben)."""
    fp = FontProperties(family="DejaVu Sans", weight="bold")
    tp = TextPath((0, 0), label, size=size, prop=fp)
    polys = tp.to_polygons(closed_only=True)
    if not polys:
        return m3d.Manifold()
    all_pts = np.vstack(polys)
    bx0, by0 = all_pts.min(axis=0)
    bx1, by1 = all_pts.max(axis=0)
    tcx, tcy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
    cs = m3d.CrossSection()
    for p in polys:
        if len(p) < 3:
            continue
        q = p - np.array([tcx, tcy])
        poly = [(float(pt[0]), float(pt[1])) for pt in q]
        area = 0.0
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            area += x0 * y1 - x1 * y0
        if abs(area) < 1e-4:
            continue
        if area < 0:
            poly = list(reversed(poly))
        sub = m3d.CrossSection([poly])
        cs = (cs - sub) + (sub - cs)
    return m3d.Manifold.extrude(cs, z1 - z0).translate([cx, cy, z0])


# ---------------------------------------------------------------------------
# Schnappverschluss-Geometrie (links = -X, rechts = +X)
# ---------------------------------------------------------------------------
def side_catch_wedge(side: int) -> m3d.Manifold:
    """Rastnase außen am Unterteil (side = -1 links, +1 rechts).
    Oben 45°-Einführschräge zum leichten Zuklicken, unten 20°-Rastkante für festen Halt.
    """
    d = 0.95                                # Auskragung außen
    y0, y1 = LATCH_CY - (LATCH_W - 1.2) / 2.0, LATCH_CY + (LATCH_W - 1.2) / 2.0
    drop = d * math.tan(math.radians(20.0)) # ≈ 0,35 mm -> sauber druckbar ohne Stützen!
    wx = OX0 if side == -1 else OX1
    prof = [
        (-0.40, CATCH_Z_BOT - drop),
        (0.00, CATCH_Z_BOT - drop),
        (d, CATCH_Z_BOT),
        (d, CATCH_Z_BOT + 0.75),
        (0.00, CATCH_Z_TOP),
        (-0.40, CATCH_Z_TOP),
    ]
    m = extrude_xz_profile_y(prof, y0, y1)
    if side == -1:
        m = m.mirror([1, 0, 0])
    return m.translate([wx, 0, 0])


def side_latch_arm(side: int) -> m3d.Manifold:
    """Handöffenbare Federlasche am Deckel (side = -1 links, +1 rechts).
    Greift im Ruhezustand spannungsfrei mit 0,15 mm Spiel unter die 20°-Rastkante.
    Druckt kopfüber stehend 100 % stützfrei mit dem Deckel!
    """
    y0, y1 = LATCH_CY - LATCH_W / 2.0, LATCH_CY + LATCH_W / 2.0
    wx = OX0 if side == -1 else OX1
    x_in = LATCH_GAP                  # 1,05 mm (0,10 mm Luft über der 0,95 mm Nase!)
    x_out = LATCH_GAP + LATCH_T       # 2,70 mm
    hk_tip = 0.15                     # Hakenspitze (0,80 mm Rastüberdeckung unter der Nase!)
    drop_hk = (x_in - hk_tip) * math.tan(math.radians(20.0))
    hook_z_out = CATCH_Z_BOT - 0.15   # 1,70 mm (0,15 mm Spiel zur Rastkante)
    hook_z_tip = hook_z_out - drop_hk # 1,37 mm (parallele 20°-Kante!)
    tab_x_out = x_out + 2.40          # 5,10 mm bequeme Griff-Lasche für zwei Finger

    prof = [
        (-0.50, Z_LID_TOP - 0.80),          # tief in Deckelkante eingebettet (unterhalb Fase)
        (-0.50, SPLIT_Z),                   # bündig mit Deckelunterkante
        (0.20, SPLIT_Z),                    # 0,2 mm Luft über der Außenkante des Unterteils
        (x_in - 0.20, SPLIT_Z),             # sauber ohne Überlappung
        (x_in, SPLIT_Z - 0.35),             # weiche Ausrundung (weniger Kerbspannung!)
        (x_in, hook_z_out),                 # gerade Federinnenseite (volle Länge!)
        (hk_tip, hook_z_tip),               # parallele 20°-Rastfläche
        (hk_tip, hook_z_tip - 0.55),        # schmale Hakenspitze
        (x_in, hook_z_tip - 1.45),          # 45°-Einführschräge zum leichten Zuklicken
        (x_in + 0.30, LATCH_BOT_Z),         # abgestumpfte Unterkante
        (tab_x_out - 0.50, LATCH_BOT_Z),
        (tab_x_out, LATCH_BOT_Z + 0.55),
        (tab_x_out, LATCH_BOT_Z + 1.85),    # griffige Fingerlasche
        (x_out, LATCH_BOT_Z + 3.60),        # 45°-Übergang (100 % stützfrei im Überkopf-Druck!)
        (x_out, Z_LID_TOP - 1.35),
        (x_out - 0.55, Z_LID_TOP - 0.80),
    ]
    area = sum(prof[i][0] * prof[(i + 1) % len(prof)][1] - prof[(i + 1) % len(prof)][0] * prof[i][1]
               for i in range(len(prof))) / 2.0
    if area < 0:
        prof = list(reversed(prof))
    arm = extrude_xz_profile_y(prof, y0, y1)

    for rz in (LATCH_BOT_Z + 0.90, LATCH_BOT_Z + 1.50):
        groove = box(tab_x_out - 0.25, y0 + 1.2, rz - 0.18, tab_x_out + 0.3, y1 - 1.2, rz + 0.18)
        arm = arm - groove

    if side == -1:
        arm = arm.mirror([1, 0, 0])
    return arm.translate([wx, 0, 0])


# ---------------------------------------------------------------------------
# Unterteil (Bottom Shell) – rechtshändig, schraubenlos, Seitenlüftung
# ---------------------------------------------------------------------------
def build_bottom(with_lan: bool = True, with_toslink: bool = True) -> m3d.Manifold:
    outer = chamfered_rrect_prism(
        OX0, OY0, OX1, OY1, OUTER_R, Z_FLOOR_BOT, SPLIT_Z,
        ch_bot=OUTER_CHAMFER, ch_top=0.0,
    )
    inner = extruded_rrect(IX0, IY0, IX1, IY1, INNER_R, Z_FLOOR_TOP, SPLIT_Z + 1.0)
    body = outer - inner

    # 4x Platinen-Abstandshalter + verjüngte Zentrierzapfen (halten die Platine exakt in Position!)
    for hx, hy in HOLES:
        body = body + cyl_z(hx, hy, Z_FLOOR_TOP - 0.1, Z_PCB_BOT, 3.45)
        body = body + cyl_z(hx, hy, Z_PCB_BOT - 0.05, -0.25, 1.45, 1.20)

    # Boden-Einlassschlitze (unter der Platine, kein direkter Staubzugang von oben)
    for i in range(6):
        vx = 28.0 + i * 6.0
        body = body - extruded_rrect(vx - 1.0, 17.0, vx + 1.0, 35.0, 1.0, Z_FLOOR_BOT - 1.0, Z_FLOOR_TOP + 1.0)

    # Seitliche Lüftungsschlitze (links & rechts, beidseits neben den Verschlüssen)
    vz_c = (SIDE_VENT_Z0 + SIDE_VENT_Z1) / 2.0
    vz_h = SIDE_VENT_Z1 - SIDE_VENT_Z0
    for vy in SIDE_VENT_YS:
        body = body - rrect_x(vy, vz_c, SIDE_VENT_W, vz_h, SIDE_VENT_W / 2.0, OX0 - 1.0, IX0 + 1.0)
        body = body - rrect_x(vy, vz_c, SIDE_VENT_W, vz_h, SIDE_VENT_W / 2.0, IX1 - 1.0, OX1 + 1.0)

    # Rastnasen außen für die beiden handöffenbaren Seitenverschlüsse
    body = body + side_catch_wedge(-1) + side_catch_wedge(+1)

    # --- Rückwand-Ausschnitte (Y = 56.0 -> Wand von IY1=56.25 bis OY1=58.65!) ---
    yw0, yw1 = IY1 - 1.0, OY1 + 1.0

    # 1. RJ45 (J2)
    if with_lan:
        body = body - box(J2_X0, yw0, J2_Z0, J2_X1, yw1, J2_Z1)
        body = body - rrect_y((J2_X0 + J2_X1) / 2.0, (J2_Z0 + J2_Z1) / 2.0,
                              (J2_X1 - J2_X0) + 0.8, (J2_Z1 - J2_Z0) + 0.8, 0.4, OY1 - 0.35, OY1 + 0.35)

    # 2. USB-C (J1) mit Steckertasche außen
    body = body - rrect_y(J1_CX, J1_CZ, J1_IN_W, J1_IN_H, J1_IN_R, yw0, yw1)
    body = body - rrect_y(J1_CX, J1_CZ, J1_PK_W, J1_PK_H, J1_PK_R, OY1 - J1_PK_DEPTH, OY1 + 1.0)
    body = body - rrect_y(J1_CX, J1_CZ, J1_PK_W + 0.8, J1_PK_H + 0.8, J1_PK_R + 0.4, OY1 - 0.25, OY1 + 0.4)

    # 3. RP-SMA-Antennenbuchse (Pigtail Fotos 2 & 3) + innenliegende Sechskant-Verdrehsicherung!
    body = body - cyl_y(ANT_CX, ANT_CZ, yw0, yw1, ANT_DIA / 2.0)
    body = body - hex_y(ANT_CX, ANT_CZ, IY1 - 0.5, IY1 + ANT_HEX_DEPTH, ANT_HEX_AF)
    body = body - cyl_y(ANT_CX, ANT_CZ, OY1 - 0.45, OY1 + 0.1, ANT_DIA / 2.0, ANT_DIA / 2.0 + 0.45)

    # 4. Toslink (U11 DLT2180) – großer Durchbruch + äußere Eintauchtasche für dicke Kabelstecker
    if with_toslink:
        u11_cz = (U11_Z0 + U11_Z1) / 2.0
        u11_h = U11_Z1 - U11_Z0
        body = body - rrect_y(U11_CX, u11_cz, U11_W, u11_h, U11_R, yw0, yw1)
        u11_pk_cz = (U11_PK_Z0 + U11_PK_Z1) / 2.0
        u11_pk_h = U11_PK_Z1 - U11_PK_Z0
        body = body - rrect_y(U11_CX, u11_pk_cz, U11_PK_W, u11_pk_h, U11_PK_R, OY1 - U11_PK_DEPTH, OY1 + 1.0)
        body = body - rrect_y(U11_CX, u11_pk_cz, U11_PK_W + 0.8, u11_pk_h + 0.8, U11_PK_R + 0.4,
                              OY1 - 0.35, OY1 + 0.35)

    # 5. 3,5-mm-Klinke (J3 PJ-320D) mit Stecker-Eintauchtasche außen
    body = body - cyl_y(J3_CX, J3_CZ, yw0, yw1, J3_IN_DIA / 2.0)
    body = body - cyl_y(J3_CX, J3_CZ, OY1 - J3_PK_DEPTH, OY1 + 1.0, J3_PK_DIA / 2.0)
    body = body - cyl_y(J3_CX, J3_CZ, OY1 - 0.4, OY1 + 0.1, J3_PK_DIA / 2.0, J3_PK_DIA / 2.0 + 0.4)

    return body


# ---------------------------------------------------------------------------
# Deckel (Top Lid) – passt in beiden Varianten 1:1 auf dasselbe Unterteil!
#   tall=False, with_toslink_cutout=True  -> 17,8 mm (1,5 mm Überstand, eng anliegende Aussparung)
#   tall=True,  with_toslink_cutout=False -> 22,2 mm (komplett geschlossen & staubfrei über 19,3 mm)
# ---------------------------------------------------------------------------
def build_lid(with_j4: bool = False, with_toslink_cutout: bool = True, tall: bool = False) -> m3d.Manifold:
    if tall:
        inner_top_z = TALL_INNER_TOP_Z
    elif with_toslink_cutout:
        inner_top_z = CONTOUR_INNER_TOP_Z
    else:
        inner_top_z = INNER_TOP_Z
    lid_top_z = inner_top_z + LID_T

    lid = chamfered_rrect_prism(
        OX0, OY0, OX1, OY1, OUTER_R, SPLIT_Z, lid_top_z,
        ch_bot=0.0, ch_top=OUTER_CHAMFER,
    )
    # Innenraum bis inner_top_z ausschneiden (solider Steg über RJ45!)
    lid = lid - extruded_rrect(IX0, IY0, IX1, IY1, INNER_R, SPLIT_Z - 1.0, inner_top_z)

    # Umlaufende Innenlippe (saubere Führung an linker, rechter und vorderer Wand)
    lx0, lx1 = IX0 + LIP_CLR, IX1 - LIP_CLR
    ly0, ly1 = IY0 + LIP_CLR, IY1 - LIP_CLR
    lr_out = max(0.5, INNER_R - LIP_CLR)
    lr_in = max(0.3, lr_out - LIP_THICK)
    lip_z0 = SPLIT_Z - LIP_DEPTH
    lip_outer = extruded_rrect(lx0, ly0, lx1, ly1, lr_out, lip_z0, inner_top_z + 0.1)
    lip_inner = extruded_rrect(lx0 + LIP_THICK, ly0 + LIP_THICK, lx1 - LIP_THICK, ly1 - LIP_THICK,
                               lr_in, lip_z0 - 0.5, inner_top_z + 0.6)
    lip = lip_outer - lip_inner
    ch = 0.5
    chamf_cut = extruded_rrect(lx0 - 0.5, ly0 - 0.5, lx1 + 0.5, ly1 + 0.5, lr_out + 0.5, lip_z0 - 0.1, lip_z0 + ch)
    lip = lip - (chamf_cut - m3d.Manifold.hull(
        extruded_rrect(lx0 + ch, ly0 + ch, lx1 - ch, ly1 - ch, max(0.2, lr_out - ch), lip_z0, lip_z0 + 0.01) +
        extruded_rrect(lx0, ly0, lx1, ly1, lr_out, lip_z0 + ch, lip_z0 + ch + 0.01)
    ))
    # Hinten komplett über die gesamte Anschlussbreite (J2 .. J3) freischneiden
    lip = lip - box(J2_X0 - 0.6, PCB_D - 2.5, lip_z0 - 1.0, J3_CX + 4.5, PCB_D + 2.0, inner_top_z + 0.2)
    if with_j4:
        lip = lip - box(J4_X0 - 0.4, -2.0, lip_z0 - 1.0, J4_X1 + 0.4, J4_Y1 + 0.4, inner_top_z + 0.2)
    lid = lid + lip

    # 4x massive Platinen-Klemmsäulen (drücken die Platine beim Einklicken klapperfrei fest!)
    for hx, hy in HOLES:
        pillar = cyl_z(hx, hy, 0.0, inner_top_z + 0.2, 3.20)
        pillar = pillar + cyl_z(hx, hy, inner_top_z - 1.2, inner_top_z + 0.1, 3.20, 4.00)
        lid = lid + pillar

    # Handöffenbare Seiten-Schnappverschlüsse (links & rechts, sitzen immer auf exakt derselben Höhe!)
    lid = lid + side_latch_arm(-1) + side_latch_arm(+1)

    # Status-LED D3 (5 mm APA106-F5, vorne links)
    lid = lid - cyl_z(D3_X, D3_Y, inner_top_z - 1.0, lid_top_z + 1.0, D3_HOLE_DIA / 2.0)
    led_ch = 1.60 if tall else (0.90 if with_toslink_cutout else D3_CHAMFER)
    lid = lid - cyl_z(D3_X, D3_Y, lid_top_z - led_ch, lid_top_z + 0.1,
                      D3_HOLE_DIA / 2.0, D3_HOLE_DIA / 2.0 + led_ch + 0.1)

    # Eng anliegende Aussparung für den DLT2180-Montageflansch (7,5 × 8,5 mm außen, innen konisch aufgeweitet)
    if with_toslink_cutout and not tall:
        outer_top = extruded_rrect(U11_BUB_X0, U11_BUB_Y0, U11_BUB_X1, U11_BUB_Y1,
                                   U11_BUB_R, lid_top_z - 0.35, lid_top_z + 0.50)
        inner_bot = extruded_rrect(U11_BUB_X0 - U11_BUB_IN_PAD_X, U11_BUB_Y0 - U11_BUB_IN_PAD_Y,
                                   U11_BUB_X1 + U11_BUB_IN_PAD_X, U11_BUB_Y1 + U11_BUB_IN_PAD_Y,
                                   U11_BUB_R + 0.6, inner_top_z - 0.50, inner_top_z + 0.05)
        taper_top = extruded_rrect(U11_BUB_X0, U11_BUB_Y0, U11_BUB_X1, U11_BUB_Y1,
                                   U11_BUB_R, lid_top_z - 0.35, lid_top_z - 0.30)
        taper_bot = extruded_rrect(U11_BUB_X0 - U11_BUB_IN_PAD_X, U11_BUB_Y0 - U11_BUB_IN_PAD_Y,
                                   U11_BUB_X1 + U11_BUB_IN_PAD_X, U11_BUB_Y1 + U11_BUB_IN_PAD_Y,
                                   U11_BUB_R + 0.6, inner_top_z - 0.05, inner_top_z + 0.01)
        lid = lid - outer_top - inner_bot - m3d.Manifold.hull(taper_top + taper_bot)
        # Dezente, echte 45°-Außenfase für edlen Abschluss (7,5×8,5 mm -> 8,2×9,2 mm an der Oberseite)
        ch_bot = extruded_rrect(U11_BUB_X0, U11_BUB_Y0, U11_BUB_X1, U11_BUB_Y1,
                                U11_BUB_R, lid_top_z - 0.35, lid_top_z - 0.34)
        ch_top = extruded_rrect(U11_BUB_X0 - 0.35, U11_BUB_Y0 - 0.35,
                                U11_BUB_X1 + 0.35, U11_BUB_Y1 + 0.35,
                                U11_BUB_R + 0.35, lid_top_z - 0.01, lid_top_z + 0.01)
        lid = lid - m3d.Manifold.hull(ch_bot + ch_top)

    # Optional: Taster SW1 (Reset) & SW2 (Boot) vorne rechts + R/B-Prägung
    if WITH_BUTTON_HOLES:
        for sx, sy in ((SW1_X, SW1_Y), (SW2_X, SW2_Y)):
            lid = lid - cyl_z(sx, sy, inner_top_z - 1.0, lid_top_z + 1.0, SW_HOLE_DIA / 2.0)
            lid = lid - cyl_z(sx, sy, lid_top_z - SW_CHAMFER, lid_top_z + 0.1,
                              SW_HOLE_DIA / 2.0, SW_HOLE_DIA / 2.0 + SW_CHAMFER + 0.1)

        lbl_depth = 0.40
        for txt, tx, ty, tsz in (
            ("R", SW1_X, SW1_Y + 3.6, 2.6),
            ("B", SW2_X, SW2_Y + 3.6, 2.6),
        ):
            t = text_solid(txt, tx, ty, lid_top_z - lbl_depth, lid_top_z + 0.2, size=tsz)
            lid = lid - t

    # Optional: Erweiterungsleiste J4 (vorne links neben D3)
    if with_j4:
        lid = lid - extruded_rrect(J4_X0, J4_Y0, J4_X1, J4_Y1, 0.6, inner_top_z - 1.0, lid_top_z + 1.0)
        lid = lid - extruded_rrect(J4_X0 - 0.35, J4_Y0 - 0.35, J4_X1 + 0.35, J4_Y1 + 0.35, 0.8,
                                   lid_top_z - 0.35, lid_top_z + 0.2)

    return lid


# ---------------------------------------------------------------------------
# Bonus: U-förmige Löt-Abstandslehre für D3 (APA106-F5, 5 mm bedrahtet)
# ---------------------------------------------------------------------------
def build_led_spacer() -> m3d.Manifold:
    w, d = 11.0, 11.0
    slot_w, slot_d = 5.6, 7.6
    base = chamfered_rrect_prism(-w / 2, -d / 2, w / 2, d / 2, 1.2, 0.0, LED_SPACER_H, ch_bot=0.3, ch_top=0.3)
    slot = box(-slot_w / 2, -d / 2 - 1.0, -0.5, slot_w / 2, -d / 2 + slot_d, LED_SPACER_H + 0.5)
    tab = chamfered_rrect_prism(-3.5, d / 2 - 1.0, 3.5, d / 2 + 8.0, 1.0, 0.0, 2.2, ch_bot=0.2, ch_top=0.2)
    return base - slot + tab


# ---------------------------------------------------------------------------
# Export & Mesh-Validierung
# ---------------------------------------------------------------------------
def to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=True)


def orient_for_print(m: m3d.Manifold, flip_lid: bool = False) -> m3d.Manifold:
    if flip_lid:
        m = m.rotate([180, 0, 0])
    bb = m.bounding_box()
    cx = (bb[0] + bb[3]) / 2.0
    cy = (bb[1] + bb[4]) / 2.0
    return m.translate([-cx, -cy, -bb[2]])


def export_stl(m: m3d.Manifold, filename: str, flip_lid: bool = False) -> dict:
    pm = orient_for_print(m, flip_lid=flip_lid)
    tm = to_trimesh(pm)
    path = os.path.join(OUT_DIR, filename)
    tm.export(path)
    ext = tm.extents
    vol_cm3 = tm.volume / 1000.0
    info = {
        "file": filename,
        "dims": (round(ext[0], 2), round(ext[1], 2), round(ext[2], 2)),
        "tris": len(tm.faces),
        "watertight": bool(tm.is_watertight),
        "vol_cm3": round(vol_cm3, 2),
        "status": str(pm.status()),
    }
    print(f"  {info['file']:32s} | {ext[0]:5.2f} x {ext[1]:5.2f} x {ext[2]:5.2f} mm | "
          f"{info['tris']:6d} tris | watertight={info['watertight']} | vol={info['vol_cm3']:5.2f} cm3 | {info['status']}")
    return info


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # Prüfe Biegedehnung der Seitenlaschen
    eff_L = (LATCH_TOP_Z - CATCH_Z_BOT)
    eps = (3.0 * LATCH_T * (LATCH_HOOK_D + 0.1)) / (2.0 * eff_L ** 2) * 100.0
    print(f"Gehäuse v2 (schraubenlos, rechtshändig, Seitenlüftung):")
    print(f"  Grundkörper: {OX1 - OX0:.2f} x {OY1 - OY0:.2f} x {Z_LID_TOP - Z_FLOOR_BOT:.2f} mm")
    print(f"  Seitenlasche: L={eff_L:.1f} mm, t={LATCH_T:.2f} mm, Dehnung≈{eps:.2f} % (PLA-sicher!)")
    print(f"  RP-SMA: X={ANT_CX:.1f}, Z={ANT_CZ:.1f}, Ø{ANT_DIA:.1f}, Hex-Sitz AF {ANT_HEX_AF:.1f} x {ANT_HEX_DEPTH:.1f} mm")
    print(f"  LED-Lehre: H={LED_SPACER_H:.2f} mm\n")

    bottom = build_bottom(with_lan=True, with_toslink=True)
    lid_cutout = build_lid(with_j4=False, with_toslink_cutout=True, tall=False)
    lid_tall = build_lid(with_j4=False, with_toslink_cutout=False, tall=True)
    bottom_no_lan = build_bottom(with_lan=False, with_toslink=True)
    bottom_no_tos = build_bottom(with_lan=True, with_toslink=False)
    lid_j4 = build_lid(with_j4=True, with_toslink_cutout=True, tall=False)
    spacer = build_led_spacer()

    print("Exportiere druckfertige STLs:")
    export_stl(bottom, "gehaeuse_unten.stl")
    export_stl(lid_cutout, "gehaeuse_oben.stl", flip_lid=True)
    export_stl(lid_tall, "gehaeuse_oben_hoch.stl", flip_lid=True)
    export_stl(bottom_no_lan, "gehaeuse_unten_ohne_lan.stl")
    export_stl(bottom_no_tos, "gehaeuse_unten_ohne_toslink.stl")
    export_stl(lid_j4, "gehaeuse_oben_mit_j4.stl", flip_lid=True)
    export_stl(spacer, "led_loetlehre_d3.stl")


if __name__ == "__main__":
    main()
