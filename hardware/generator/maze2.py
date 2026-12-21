"""Rasterrouter (A*) für Restverbindungen – Version 2.

Aufruf mit KiCad-Python:
    python.exe maze2.py route  <drc.json> [NETZ,NETZ,...]     normale Wegsuche
    python.exe maze2.py ripup  <drc.json> [NETZ,...]          fremde Bahnen dürfen aufgerissen werden
    python.exe maze2.py fanout <drc.json> GND                  Pads per kurzem Via an Ebenen anbinden

Raster: Sperrzonen = Kupfer fremder Netze + max(Klassenabstand beider Netze) + halbe Bahnbreite.
Geprüft wird die einzelne Rasterzelle. Eigenes Kupfer ist immer passierbar. Diagonalschritte nur,
wenn beide Nachbarzellen frei sind (kein Anschneiden von Ecken).
"""
import heapq
import json
import math
import os
import re
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))
G = float(os.environ.get("MAZE_GRID", "0.1"))
LAYERS = [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
CLS = {"Default": 0.127, "Power": 0.2, "PoE": 0.5}
MARGIN = 0.012
VIA_D, VIA_DRILL = 0.55, 0.3
VIA_COST = 25
EDGE_CLEAR = 0.35
HOLE_CLEAR = 0.3


def mm(v):
    return pcbnew.ToMM(v)


def V(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


class HoleSet:
    """Bohrungen (x, y, Radius, Netzcode), in 1-mm-Fächern für schnelle Nachbarsuche."""

    def __init__(self):
        self.bins = {}

    def append(self, h):
        self.bins.setdefault((int(h[0]), int(h[1])), []).append(h)

    def near(self, x, y):
        ix, iy = int(x), int(y)
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                yield from self.bins.get((ix + dx, iy + dy), ())


class Grid:
    """occ: 0 frei, >0 Netzcode, -1 gesperrt (mehrere Netze/Rand)."""

    def __init__(self, w, h, rcls, half_w):
        self.nx, self.ny = int(w / G) + 2, int(h / G) + 2
        self.occ = {l: bytearray(0) for l in LAYERS}
        n = self.nx * self.ny
        self.occ = {l: [0] * n for l in LAYERS}
        self.hard = {l: bytearray(n) for l in LAYERS}       # Rand, Sperrflächen
        self.rcls, self.half_w = rcls, half_w
        self.holes = HoleSet()   # alle Bohrungen: Bohrabstand für neue Vias

    def r_obs(self, cls_name):
        return max(CLS.get(cls_name, 0.2), CLS.get(self.rcls, 0.127)) + self.half_w + MARGIN

    def _set(self, l, k, code, force):
        occ = self.occ[l]
        if force:
            occ[k] = code
        elif occ[k] == 0:
            occ[k] = code
        elif occ[k] != code:
            occ[k] = -1

    def disk(self, l, x, y, r, code, force=False):
        i0, i1 = max(0, math.ceil((x - r) / G)), min(self.nx - 1, math.floor((x + r) / G))
        j0, j1 = max(0, math.ceil((y - r) / G)), min(self.ny - 1, math.floor((y + r) / G))
        r2 = r * r
        for j in range(j0, j1 + 1):
            dy = j * G - y
            for i in range(i0, i1 + 1):
                dx = i * G - x
                if dx * dx + dy * dy <= r2:
                    self._set(l, j * self.nx + i, code, force)

    def seg(self, l, x1, y1, x2, y2, r, code, force=False):
        i0, i1 = max(0, math.ceil((min(x1, x2) - r) / G)), min(self.nx - 1, math.floor((max(x1, x2) + r) / G))
        j0, j1 = max(0, math.ceil((min(y1, y2) - r) / G)), min(self.ny - 1, math.floor((max(y1, y2) + r) / G))
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        r2 = r * r
        for j in range(j0, j1 + 1):
            py = j * G
            for i in range(i0, i1 + 1):
                px = i * G
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
                ex, ey = x1 + t * dx - px, y1 + t * dy - py
                if ex * ex + ey * ey <= r2:
                    self._set(l, j * self.nx + i, code, force)

    def rect(self, l, x0, y0, x1, y1, r, code, force=False):
        """Achsparalleles Rechteck, um r aufgeweitet (abgerundete Ecken)."""
        i0, i1 = max(0, math.ceil((x0 - r) / G)), min(self.nx - 1, math.floor((x1 + r) / G))
        j0, j1 = max(0, math.ceil((y0 - r) / G)), min(self.ny - 1, math.floor((y1 + r) / G))
        r2 = r * r
        for j in range(j0, j1 + 1):
            py = j * G
            ddy = 0.0 if y0 <= py <= y1 else min(abs(py - y0), abs(py - y1))
            for i in range(i0, i1 + 1):
                px = i * G
                ddx = 0.0 if x0 <= px <= x1 else min(abs(px - x0), abs(px - x1))
                if ddx * ddx + ddy * ddy <= r2:
                    self._set(l, j * self.nx + i, code, force)

    def passable(self, l, i, j, code):
        if not (0 <= i < self.nx and 0 <= j < self.ny):
            return False
        k = j * self.nx + i
        if self.hard[l][k]:
            return False
        c = self.occ[l][k]
        return c == 0 or c == code


def pad_box(pad):
    bb = pad.GetBoundingBox()
    return mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())


def build(board, rcls, half_w, with_tracks=True):
    bb = board.GetBoardEdgesBoundingBox()
    w, h = mm(bb.GetRight()), mm(bb.GetBottom())
    g = Grid(w, h, rcls, half_w)
    # Rand
    e = EDGE_CLEAR + half_w
    for l in LAYERS:
        hd = g.hard[l]
        for j in range(g.ny):
            for i in range(g.nx):
                x, y = i * G, j * G
                if x < e or y < e or x > w - e or y > h - e:
                    hd[j * g.nx + i] = 1
    # Sperrflächen
    for z in board.Zones():
        if not z.GetIsRuleArea():
            continue
        if not (z.GetDoNotAllowTracks() or z.GetZoneName() == "PoE-Korridor"):
            continue
        zb = z.GetBoundingBox()
        d = half_w + 0.05
        offs = [(0, 0), (d, 0), (-d, 0), (0, d), (0, -d)]
        ol = z.Outline()
        for l in [l for l in LAYERS if z.IsOnLayer(l)]:          # nur die Lagen der Sperrfläche
            hd = g.hard[l]
            for j in range(max(0, int(mm(zb.GetTop()) / G) - 3), min(g.ny, int(mm(zb.GetBottom()) / G) + 4)):
                for i in range(max(0, int(mm(zb.GetLeft()) / G) - 3), min(g.nx, int(mm(zb.GetRight()) / G) + 4)):
                    x, y = i * G, j * G
                    if any(ol.Contains(V(x + ox, y + oy)) for ox, oy in offs):
                        hd[j * g.nx + i] = 1
    # Zusätzliche Sperrfelder aus der Umgebung: MAZE_BLOCK="x0,y0,x1,y1[,F|In2|B];..." (ohne Lage: alle Lagen)
    lay_names = {"F": pcbnew.F_Cu, "In2": pcbnew.In2_Cu, "B": pcbnew.B_Cu}
    for blk in filter(None, os.environ.get("MAZE_BLOCK", "").split(";")):
        parts = blk.split(",")
        bx0, by0, bx1, by1 = (float(v) for v in parts[:4])
        e2 = half_w + 0.05
        for l in ([lay_names[parts[4]]] if len(parts) > 4 else LAYERS):
            hd = g.hard[l]
            for j in range(max(0, int((by0 - e2) / G)), min(g.ny, int((by1 + e2) / G) + 2)):
                for i in range(max(0, int((bx0 - e2) / G)), min(g.nx, int((bx1 + e2) / G) + 2)):
                    if bx0 - e2 <= i * G <= bx1 + e2 and by0 - e2 <= j * G <= by1 + e2:
                        hd[j * g.nx + i] = 1
    # Nur bestimmte Lagen zulassen: MAZE_LAYERS="F" (z. B. Analogausgang nur oben, ohne Vias)
    allowed = os.environ.get("MAZE_LAYERS")
    if allowed:
        keep = {lay_names[n] for n in allowed.split(",")}
        for l in LAYERS:
            if l not in keep:
                g.hard[l] = bytearray(b"") * len(g.hard[l])
    exact = []
    # Pads: exakte Form über KiCads Treffertest (Ovale, gedrehte Pads, Langlöcher)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            code = pad.GetNetCode() or -1
            cls_name = pad.GetNetClassName() if code > 0 else "Default"
            x0, y0, x1, y1 = pad_box(pad)
            r = g.r_obs(cls_name)
            acc = pcbnew.FromMM(r)
            lays = [l for l in LAYERS if pad.IsOnLayer(l)]
            if not lays:
                continue
            for j in range(max(0, math.ceil((y0 - r) / G)), min(g.ny - 1, math.floor((y1 + r) / G)) + 1):
                for i in range(max(0, math.ceil((x0 - r) / G)), min(g.nx - 1, math.floor((x1 + r) / G)) + 1):
                    p = V(i * G, j * G)
                    if pad.HitTest(p, acc):
                        inside = code > 0 and pad.HitTest(p, 0)
                        for l in lays:
                            g._set(l, j * g.nx + i, code, False)
                            if inside:
                                exact.append(("cell", l, j * g.nx + i, code))
            if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
                d = max(mm(pad.GetDrillSize().x), mm(pad.GetDrillSize().y))
                p = pad.GetPosition()
                for l in LAYERS:
                    if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                        g.disk(l, mm(p.x), mm(p.y), d / 2 + HOLE_CLEAR + half_w, -1)
    # Leiterbahnen, Vias
    # ohne with_tracks (Rip-up-Raster) bleiben gesperrte Bahnen/Vias und PoE trotzdem Hindernis
    for t in (t for t in board.GetTracks() if with_tracks or t.IsLocked() or t.GetNetClassName() == "PoE"):
        code = t.GetNetCode() or -1
        cls_name = t.GetNetClassName() if code > 0 else "Default"
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            r = mm(t.GetWidth(pcbnew.F_Cu)) / 2
            for l in LAYERS:
                g.disk(l, mm(p.x), mm(p.y), r + g.r_obs(cls_name), code)
        elif t.GetLayer() in LAYERS:
            s, e2 = t.GetStart(), t.GetEnd()
            r = mm(t.GetWidth()) / 2
            g.seg(t.GetLayer(), mm(s.x), mm(s.y), mm(e2.x), mm(e2.y), r + g.r_obs(cls_name), code)
    # eigenes Kupfer immer passierbar
    for kind, l, geo, code in exact:
        if kind == "cell":
            g.occ[l][geo] = code
        elif kind == "rect":
            g.rect(l, *geo, 0.0, code, force=True)
        elif kind == "disk":
            g.disk(l, geo[0], geo[1], geo[2], code, force=True)
        else:
            g.seg(l, *geo[:4], geo[4], code, force=True)
    # Bohrungen (Vias, Durchsteckpads, NPTH) für den Bohrabstand neuer Vias
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            g.holes.append((mm(p.x), mm(p.y), mm(t.GetDrillValue()) / 2, t.GetNetCode()))
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetDrillSize().x > 0:
                p = pad.GetPosition()
                g.holes.append((mm(p.x), mm(p.y), max(mm(pad.GetDrillSize().x), mm(pad.GetDrillSize().y)) / 2,
                                pad.GetNetCode() or -1))
    return g


HOLE_SAME, HOLE_DIFF = 0.254, 0.5      # Bohrung zu Bohrung im selben / zwischen verschiedenen Netzen


def holes_ok(g, x, y, code):
    for hx, hy, hr, hc in g.holes.near(x, y):
        need = hr + VIA_DRILL / 2 + (HOLE_SAME if hc == code else HOLE_DIFF) + 0.02
        if abs(hx - x) < need and abs(hy - y) < need and math.hypot(hx - x, hy - y) < need:
            return False
    return True


def via_ok(g, i, j, code, soft=None):
    """Via passt, wenn auf allen Lagen ein Kreis (Via-Radius - halbe Bahnbreite) frei ist."""
    rc = int(math.ceil((VIA_D / 2 - g.half_w + 0.75 * G) / G))   # + Rasterschlupf (Diagonale)
    if not holes_ok(g, i * G, j * G, code):
        return None
    hit_soft = False
    for l in LAYERS:
        for dj in range(-rc, rc + 1):
            for di in range(-rc, rc + 1):
                if di * di + dj * dj > rc * rc:
                    continue
                if not g.passable(l, i + di, j + dj, code):
                    if soft is not None and soft.passable(l, i + di, j + dj, code):
                        hit_soft = True
                        continue
                    return None
    return hit_soft


STEPS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]


def astar(g, code, starts, goals, soft=None, penalty=40.0, max_exp=3_000_000):
    """soft: Raster ohne Leiterbahnen – Zellen, die nur in g blockiert sind, kosten 'penalty'."""
    gx = sum(c[1] for c in goals) / len(goals)
    gy = sum(c[2] for c in goals) / len(goals)
    goal_set = set(goals)

    endpoints = set(starts) | goal_set

    def cell_cost(l, i, j):
        if (l, i, j) in endpoints or g.passable(l, i, j, code):
            return 0.0
        if soft is not None and soft.passable(l, i, j, code):
            return penalty
        return None

    best, prev, q = {}, {}, []
    for s in starts:
        if cell_cost(*s) is None:
            continue
        best[s] = 0.0
        heapq.heappush(q, (math.hypot(s[1] - gx, s[2] - gy), 0.0, s))
    n = 0
    while q:
        f, c, cur = heapq.heappop(q)
        if c > best.get(cur, 1e18):
            continue
        if cur in goal_set:
            path = [cur]
            while cur in prev:
                cur = prev[cur]
                path.append(cur)
            return path[::-1]
        n += 1
        if n > max_exp:
            return None
        l, i, j = cur
        for di, dj, w in STEPS:
            cc = cell_cost(l, i + di, j + dj)
            if cc is None:
                continue
            if di and dj and (cell_cost(l, i + di, j) is None or cell_cost(l, i, j + dj) is None):
                continue
            nb = (l, i + di, j + dj)
            nc = c + w + cc + (0.3 if l == LAYERS[1] else 0.0)
            if nc < best.get(nb, 1e18):
                best[nb] = nc
                prev[nb] = cur
                heapq.heappush(q, (nc + math.hypot(i + di - gx, j + dj - gy) * 0.95, nc, nb))
        v = via_ok(g, i, j, code, soft)
        if v is not None:
            vc = VIA_COST + (penalty * 3 if v else 0.0)
            for l2 in LAYERS:
                if l2 != l:
                    nb = (l2, i, j)
                    if c + vc < best.get(nb, 1e18):
                        best[nb] = c + vc
                        prev[nb] = cur
                        heapq.heappush(q, (c + vc + math.hypot(i - gx, j - gy) * 0.95, c + vc, nb))
    return None


LAYER_BY_NAME = {"F.Cu": pcbnew.F_Cu, "In1.Cu": pcbnew.In1_Cu, "In2.Cu": pcbnew.In2_Cu, "B.Cu": pcbnew.B_Cu}


def find_item(board, pos, code):
    """Element zu einem DRC-Eintrag. pos = (x, y[, Beschreibung]); die Beschreibung (»Pad …«, »Via …«,
    »Leiterbahn … auf B.Cu«) legt Art und Lage fest – wichtig, wenn zwei offene Enden aufeinanderliegen."""
    x, y = pos[0], pos[1]
    desc = pos[2] if len(pos) > 2 else ""
    kind = "pad" if desc.startswith("Pad") or "pad" in desc[:20].lower() else         "via" if desc.startswith("Via") else "track" if desc.startswith("Leiterbahn") else None
    m = re.search(r"auf (F\.Cu|In1\.Cu|In2\.Cu|B\.Cu)", desc)
    layer = LAYER_BY_NAME[m.group(1)] if m and kind == "track" else None
    best = None
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() == code and kind in (None, "pad"):
                p = pad.GetPosition()
                d = math.hypot(mm(p.x) - x, mm(p.y) - y)
                if best is None or d < best[0]:
                    best = (d, pad)
    for t in board.GetTracks():
        if t.GetNetCode() != code:
            continue
        is_via = t.GetClass() == "PCB_VIA"
        if kind == "via" and not is_via or kind == "track" and (is_via or (layer is not None and t.GetLayer() != layer))                 or kind == "pad":
            continue
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            d = math.hypot(mm(p.x) - x, mm(p.y) - y)
        else:
            s, e = t.GetStart(), t.GetEnd()
            d = min(math.hypot(mm(s.x) - x, mm(s.y) - y), math.hypot(mm(e.x) - x, mm(e.y) - y))
        if best is None or d < best[0]:
            best = (d, t)
    if best is None and desc:              # Filter zu streng: ohne Art/Lage suchen
        return find_item(board, (x, y), code)
    return best[1]


def item_cells(item):
    """Rasterzellen im Kupfer des Elements + Funktion für den exakten Anschlusspunkt."""
    cells = set()
    if isinstance(item, pcbnew.PAD):
        x0, y0, x1, y1 = pad_box(item)
        for l in LAYERS:
            if item.IsOnLayer(l):
                for j in range(math.ceil(y0 / G), math.floor(y1 / G) + 1):
                    for i in range(math.ceil(x0 / G), math.floor(x1 / G) + 1):
                        cells.add((l, i, j))
        p = item.GetPosition()
        anchor = lambda x, y, l=None, p=p: (mm(p.x), mm(p.y))
    elif item.GetClass() == "PCB_VIA":
        p = item.GetPosition()
        for l in LAYERS:
            cells.add((l, round(mm(p.x) / G), round(mm(p.y) / G)))
        anchor = lambda x, y, l=None, p=p: (mm(p.x), mm(p.y))
    else:
        s, e = item.GetStart(), item.GetEnd()
        sx, sy, ex, ey = mm(s.x), mm(s.y), mm(e.x), mm(e.y)
        r = mm(item.GetWidth()) / 2
        for j in range(math.ceil((min(sy, ey) - r) / G), math.floor((max(sy, ey) + r) / G) + 1):
            for i in range(math.ceil((min(sx, ex) - r) / G), math.floor((max(sx, ex) + r) / G) + 1):
                px, py = i * G, j * G
                dx, dy = ex - sx, ey - sy
                L2 = dx * dx + dy * dy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - sx) * dx + (py - sy) * dy) / L2))
                if math.hypot(sx + t * dx - px, sy + t * dy - py) <= r:
                    cells.add((item.GetLayer(), i, j))

        def anchor(x, y, l=None, sx=sx, sy=sy, ex=ex, ey=ey):
            dx, dy = ex - sx, ey - sy
            L2 = dx * dx + dy * dy
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - sx) * dx + (y - sy) * dy) / L2))
            return sx + t * dx, sy + t * dy
    return cells, anchor


def item_layers(item):
    if isinstance(item, pcbnew.PAD):
        return {l for l in LAYERS if item.IsOnLayer(l)}
    if item.GetClass() == "PCB_VIA":
        return set(LAYERS)
    return {item.GetLayer()}


def cluster(board, item, code):
    """Alle gleichnetzigen Elemente, die mit 'item' bereits leitend verbunden sind
    (Bahnenden aufeinander, Bahnende im Via oder im Pad)."""
    pads = [p for fp in board.GetFootprints() for p in fp.Pads() if p.GetNetCode() == code]
    tracks = [t for t in board.GetTracks() if t.GetNetCode() == code]

    def ends(it):
        if isinstance(it, pcbnew.PAD) or it.GetClass() == "PCB_VIA":
            return [it.GetPosition()]
        return [it.GetStart(), it.GetEnd()]

    def touch(a, b):
        if not (item_layers(a) & item_layers(b)):
            return False
        for pa in ends(a):
            for pb in ends(b):
                if (pa - pb).EuclideanNorm() < 2000:
                    return True
        for x, y in ((a, b), (b, a)):
            if isinstance(x, pcbnew.PAD) or x.GetClass() == "PCB_VIA":
                for pe in ends(y):
                    if x.HitTest(pe, 0):
                        return True
        return False

    pool = [(o.m_Uuid.AsString(), o) for o in pads + tracks]
    ids = {item.m_Uuid.AsString()}
    seen, todo = [item], [item]
    while todo:
        cur = todo.pop()
        for uid, o in pool:
            if uid in ids:
                continue
            if touch(cur, o):
                ids.add(uid)
                seen.append(o)
                todo.append(o)
    return seen


def cluster_cells(board, item, code):
    """Startzellen aus dem ganzen verbundenen Kupfer; Anschlusspunkt auf dem passenden Element."""
    parts = [(it, *item_cells(it)) for it in cluster(board, item, code)]
    cells = set()
    for _, c, _ in parts:
        cells |= c

    def anchor(x, y, l=None):
        best = None
        for it, _, anc in parts:
            if l is not None and l not in item_layers(it):
                continue
            ax, ay = anc(x, y)
            d = math.hypot(ax - x, ay - y)
            if best is None or d < best[0]:
                best = (d, (ax, ay))
        return best[1] if best else (x, y)
    return cells, anchor


def commit(board, grids, path, ni, width, anc_a=None, anc_b=None, via_at_end=False):
    pts = [(l, i * G, j * G) for (l, i, j) in path]
    if anc_a:
        ax, ay = anc_a(pts[0][1], pts[0][2], pts[0][0])
        if math.hypot(ax - pts[0][1], ay - pts[0][2]) > 1e-4:
            pts.insert(0, (pts[0][0], ax, ay))
    if anc_b:
        bx, by = anc_b(pts[-1][1], pts[-1][2], pts[-1][0])
        if math.hypot(bx - pts[-1][1], by - pts[-1][2]) > 1e-4:
            pts.append((pts[-1][0], bx, by))
    code = ni.GetNetCode()
    cls_name = ni.GetNetClassName()
    new_items = []
    k = 0
    while k < len(pts) - 1:
        l, x, y = pts[k]
        if pts[k + 1][0] != l:
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(V(x, y)); v.SetWidth(pcbnew.FromMM(VIA_D)); v.SetDrill(pcbnew.FromMM(VIA_DRILL))
            v.SetNet(ni); board.Add(v)
            new_items.append(("via", x, y))
            for g in grids:
                g.holes.append((x, y, VIA_DRILL / 2, code))
            k += 1
            continue
        m = k + 1
        d0 = (round((pts[m][1] - x) / G, 3), round((pts[m][2] - y) / G, 3))
        while m + 1 < len(pts) and pts[m + 1][0] == l and \
                (round((pts[m + 1][1] - pts[m][1]) / G, 3), round((pts[m + 1][2] - pts[m][2]) / G, 3)) == d0:
            m += 1
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(x, y)); t.SetEnd(V(pts[m][1], pts[m][2])); t.SetLayer(l)
        t.SetWidth(pcbnew.FromMM(width)); t.SetNet(ni)
        board.Add(t)
        new_items.append(("seg", l, x, y, pts[m][1], pts[m][2]))
        k = m
    for g in grids:
        for it in new_items:
            if it[0] == "via":
                for l in LAYERS:
                    g.disk(l, it[1], it[2], VIA_D / 2 + g.r_obs(cls_name), code)
                    g.disk(l, it[1], it[2], VIA_D / 2, code, force=True)
            else:
                g.seg(it[1], *it[2:], width / 2 + g.r_obs(cls_name), code)
                g.seg(it[1], *it[2:], width / 2, code, force=True)


def seg_dist(a, b, c, d):
    def pt_seg(p, s, e):
        dx, dy = e[0] - s[0], e[1] - s[1]
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - s[0]) * dx + (p[1] - s[1]) * dy) / L2))
        return math.hypot(s[0] + t * dx - p[0], s[1] + t * dy - p[1])

    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    if (ccw(a, c, d) > 0) != (ccw(b, c, d) > 0) and (ccw(a, b, c) > 0) != (ccw(a, b, d) > 0):
        return 0.0
    return min(pt_seg(a, c, d), pt_seg(b, c, d), pt_seg(c, a, b), pt_seg(d, a, b))


def victims(board, code, rcls, path, width):
    pts = [(l, i * G, j * G) for (l, i, j) in path]
    segs = [(l1, (x1, y1), (x2, y2)) for (l1, x1, y1), (l2, x2, y2) in zip(pts, pts[1:]) if l1 == l2]
    vias = [(x1, y1) for (l1, x1, y1), (l2, x2, y2) in zip(pts, pts[1:]) if l1 != l2]
    out = []
    for t in board.GetTracks():
        if t.GetNetCode() == code or t.IsLocked() or t.GetNetClassName() == "PoE":
            continue
        cl = max(CLS.get(t.GetNetClassName(), 0.2), CLS.get(rcls, 0.127)) + 0.02
        if t.GetClass() == "PCB_VIA":
            p = (mm(t.GetPosition().x), mm(t.GetPosition().y))
            r = mm(t.GetWidth(pcbnew.F_Cu)) / 2
            hit = any(seg_dist(p, p, a, b) < r + width / 2 + cl for (_, a, b) in segs) or \
                any(math.hypot(p[0] - vx, p[1] - vy) < r + VIA_D / 2 + cl for vx, vy in vias)
        else:
            s, e = t.GetStart(), t.GetEnd()
            a2, b2 = (mm(s.x), mm(s.y)), (mm(e.x), mm(e.y))
            r = mm(t.GetWidth()) / 2
            hit = any(l == t.GetLayer() and seg_dist(a, b, a2, b2) < r + width / 2 + cl for (l, a, b) in segs) or \
                any(seg_dist((vx, vy), (vx, vy), a2, b2) < r + VIA_D / 2 + cl for vx, vy in vias)
        if hit:
            out.append(t)
    return out


def connections(drc, nets):
    for v in drc["unconnected_items"]:
        a, b = v["items"][0], v["items"][1]
        m = re.search(r"\[([^\]]+)\]", a["description"])
        if not m:
            continue
        name = m.group(1)
        if nets and name not in nets:
            continue
        if not nets and name == "GND":
            continue
        yield name, (a["pos"]["x"], a["pos"]["y"], a["description"]), (b["pos"]["x"], b["pos"]["y"], b["description"])


def width_for(ni):
    return float(os.environ.get("MAZE_POWER_W", "0.25")) if ni.GetNetClassName() == "Power" else 0.127


def run(drc_path, nets, ripup):
    drc = json.load(open(drc_path, encoding="utf-8"))
    board = pcbnew.LoadBoard(PCB)
    conns = list(connections(drc, nets))
    grids = {}
    done = fail = 0
    ripped = set()
    for name, pa, pb in conns:
        ni = board.FindNet(name)
        if ni.GetNetClassName() == "PoE":
            continue
        cls_name = ni.GetNetClassName()
        width = width_for(ni)
        key = (cls_name, width)
        if key not in grids or ripup:
            print(f"Raster für {cls_name}/{width} mm ...", flush=True)
            grids[key] = build(board, cls_name, width / 2)
        g = grids[key]
        code = ni.GetNetCode()
        ia, ib = find_item(board, pa, code), find_item(board, pb, code)
        pa, pb = pa[:2], pb[:2]
        sa, anc_a = cluster_cells(board, ia, code)
        sb, anc_b = cluster_cells(board, ib, code)
        soft = build(board, cls_name, width / 2, with_tracks=False) if ripup else None
        path = astar(g, code, list(sa), list(sb), soft)
        if path:
            if ripup:
                vs = victims(board, code, cls_name, path, width)
                for t in vs:
                    ripped.add(t.GetNetname())
                    board.Remove(t)
                if vs:
                    print(f"  {name}: {len(vs)} fremde Bahnen/Vias entfernt", flush=True)
            commit(board, list(grids.values()), path, ni, width, anc_a, anc_b)
            done += 1
            print(f"  geroutet {name}", flush=True)
        else:
            fail += 1
            print(f"  NICHT geroutet {name} {pa} -> {pb}", flush=True)
    board.Save(PCB)
    print(f"fertig: {done} geroutet, {fail} offen" + (f"; neu zu verlegen: {', '.join(sorted(ripped))}" if ripped else ""))


def fanout(drc_path, nets):
    """Offene Pads der Ebenen-Netze bekommen einen kurzen Stummel + Via (Anbindung an die Ebene)."""
    drc = json.load(open(drc_path, encoding="utf-8"))
    board = pcbnew.LoadBoard(PCB)
    done = fail = 0
    seen = set()
    grids = {}
    for v in drc["unconnected_items"]:
        for it in v["items"]:
            m = re.search(r"\[([^\]]+)\]", it["description"])
            if not m or m.group(1) not in nets or not it["description"].startswith("Pad"):
                continue
            key = (round(it["pos"]["x"], 2), round(it["pos"]["y"], 2))
            if key in seen:
                continue
            seen.add(key)
            ni = board.FindNet(m.group(1))
            w = 0.25
            gk = ni.GetNetClassName()
            if gk not in grids:
                grids[gk] = build(board, gk, w / 2)
            g = grids[gk]
            code = ni.GetNetCode()
            pad = find_item(board, (it["pos"]["x"], it["pos"]["y"]), code)
            cells, anc = item_cells(pad)
            cells = [c for c in cells if c[0] == pcbnew.F_Cu] or list(cells)
            x0, y0, x1, y1 = pad_box(pad)
            # Dijkstra bis zur nächsten Via-tauglichen Zelle außerhalb des Pads
            best, prev, q = {}, {}, []
            for s in cells:
                best[s] = 0.0
                heapq.heappush(q, (0.0, s))
            found = None
            while q:
                c, cur = heapq.heappop(q)
                if c > best.get(cur, 1e18) or c > 35:
                    continue
                l, i, j = cur
                x, y = i * G, j * G
                outside = not (x0 - 0.25 <= x <= x1 + 0.25 and y0 - 0.25 <= y <= y1 + 0.25)
                if outside and via_ok(g, i, j, code) is not None:
                    found = cur
                    break
                for di, dj, wgt in STEPS:
                    if not g.passable(l, i + di, j + dj, code):
                        continue
                    if di and dj and (not g.passable(l, i + di, j, code) or not g.passable(l, i, j + dj, code)):
                        continue
                    nb = (l, i + di, j + dj)
                    if c + wgt < best.get(nb, 1e18):
                        best[nb] = c + wgt
                        prev[nb] = cur
                        heapq.heappush(q, (c + wgt, nb))
            if found:
                path = [found]
                cur = found
                while cur in prev:
                    cur = prev[cur]
                    path.append(cur)
                path = path[::-1]
                other = LAYERS[2] if found[0] != LAYERS[2] else LAYERS[0]
                commit(board, list(grids.values()), path + [(other, found[1], found[2])], ni, w, anc, None)
                done += 1
            else:
                fail += 1
                print("  kein Platz für Via:", it["description"][:60], key, flush=True)
    board.Save(PCB)
    print(f"Fanout: {done} Vias gesetzt, {fail} ohne Platz")


if __name__ == "__main__":
    mode, drc_path = sys.argv[1], sys.argv[2]
    nets = set(sys.argv[3].split(",")) if len(sys.argv) > 3 and sys.argv[3] else set()
    if mode == "route":
        run(drc_path, nets, False)
    elif mode == "ripup":
        run(drc_path, nets, True)
    elif mode == "fanout":
        fanout(drc_path, nets)
