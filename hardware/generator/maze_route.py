"""Rasterrouter (A*) für die Restverbindungen, die der Autorouter offen gelassen hat.

Aufruf mit KiCad-Python:  python.exe maze_route.py <drc.json>
<drc.json> ist ein kicad-cli-DRC-Bericht (JSON) der aktuellen Platine; daraus kommen die offenen
Verbindungen. GND wird übersprungen (Masseflächen). Signallagen: F.Cu, In2.Cu, B.Cu.
Hindernisse = Kupfer anderer Netze + Abstand + halbe Bahnbreite, Bohrungen, Sperrflächen, Rand.
"""
import heapq
import json
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.abspath(os.path.join(HERE, "..", "Sendspin-Player.kicad_pcb"))
G = float(os.environ.get("MAZE_GRID", "0.1"))   # Rasterweite in mm
LAYERS = [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
LNAME = {pcbnew.F_Cu: "F.Cu", pcbnew.In2_Cu: "In2.Cu", pcbnew.B_Cu: "B.Cu"}
CLEAR = 0.157               # Default-Abstand 0,127 mm + 0,03 mm Reserve
CLS = {"Default": 0.127, "Power": 0.2, "PoE": 0.5}
ROUTE_EXTRA = 0.0           # Zusatzabstand, wenn das zu verlegende Netz eine größere Klasse hat
CLR = {}                    # Netzcode -> Aufschlag (netzklassenabhängig)


def infl(code):
    return CLR.get(code, CLEAR)
VIA_D, VIA_DRILL = 0.55, 0.3
VIA_COST = 30
EDGE = 0.4


def mm(v):
    return pcbnew.ToMM(v)


def V(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


class Grid:
    def __init__(self, w, h):
        self.nx, self.ny = int(math.ceil(w / G)) + 1, int(math.ceil(h / G)) + 1
        n = self.nx * self.ny
        # pro Lage: Netzcode des Kupfers (0 = frei, -1 = gesperrt für alle)
        self.occ = {l: [0] * n for l in LAYERS}

    def idx(self, i, j):
        return j * self.nx + i

    def mark_disk(self, layer, x, y, r, code):
        occ = self.occ[layer]
        i0, i1 = max(0, int((x - r) / G)), min(self.nx - 1, int((x + r) / G) + 1)
        j0, j1 = max(0, int((y - r) / G)), min(self.ny - 1, int((y + r) / G) + 1)
        r2 = r * r
        for j in range(j0, j1 + 1):
            dy = j * G - y
            base = j * self.nx
            for i in range(i0, i1 + 1):
                dx = i * G - x
                if dx * dx + dy * dy <= r2:
                    k = base + i
                    if occ[k] == 0 or code == -1:
                        occ[k] = code
                    elif occ[k] != code:
                        occ[k] = -1

    def mark_seg(self, layer, x1, y1, x2, y2, r, code):
        occ = self.occ[layer]
        i0, i1 = max(0, int((min(x1, x2) - r) / G)), min(self.nx - 1, int((max(x1, x2) + r) / G) + 1)
        j0, j1 = max(0, int((min(y1, y2) - r) / G)), min(self.ny - 1, int((max(y1, y2) + r) / G) + 1)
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
                    k = j * self.nx + i
                    if occ[k] == 0 or code == -1:
                        occ[k] = code
                    elif occ[k] != code:
                        occ[k] = -1

    def mark_rect(self, layer, x0, y0, x1, y1, code):
        occ = self.occ[layer]
        for j in range(max(0, int(y0 / G)), min(self.ny - 1, int(y1 / G) + 1) + 1):
            for i in range(max(0, int(x0 / G)), min(self.nx - 1, int(x1 / G) + 1) + 1):
                k = j * self.nx + i
                if occ[k] == 0 or code == -1:
                    occ[k] = code
                elif occ[k] != code:
                    occ[k] = -1


def pad_shapes(pad):
    """Pad als Liste von (x0, y0, x1, y1) (achsparallele Hülle) bzw. Kreis."""
    bb = pad.GetBoundingBox()
    return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))


def build_grid(board, w, h, net_widths, with_tracks=True):
    g = Grid(w, h)
    cls = {"Default": 0.127, "Power": 0.2, "PoE": 0.5}
    for name, ni in board.GetNetsByName().items():
        c = cls.get(ni.GetNetClassName(), 0.2)
        CLR[ni.GetNetCode()] = c + 0.03
    infl_default = CLEAR
    # Rand
    for l in LAYERS:
        g.mark_rect(l, 0, 0, w, EDGE, -1)
        g.mark_rect(l, 0, h - EDGE, w, h, -1)
        g.mark_rect(l, 0, 0, EDGE, h, -1)
        g.mark_rect(l, w - EDGE, 0, w, h, -1)
    # Pads
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            code = pad.GetNetCode() or -1
            x0, y0, x1, y1 = pad_shapes(pad)
            r = infl(code)
            for l in LAYERS:
                if pad.IsOnLayer(l):
                    g.mark_rect(l, x0 - r, y0 - r, x1 + r, y1 + r, code)
            if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
                d = max(mm(pad.GetDrillSize().x), mm(pad.GetDrillSize().y))
                p = pad.GetPosition()
                for l in LAYERS:
                    g.mark_disk(l, mm(p.x), mm(p.y), d / 2 + 0.3, code if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else -1)
    # Leiterbahnen und Vias
    for t in (board.GetTracks() if with_tracks else []):
        code = t.GetNetCode() or -1
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            for l in LAYERS:
                g.mark_disk(l, mm(p.x), mm(p.y), mm(t.GetWidth(l)) / 2 + infl(code), code)
        elif t.GetClass() in ("PCB_TRACK", "PCB_ARC"):
            if t.GetLayer() in LAYERS:
                s, e = t.GetStart(), t.GetEnd()
                g.mark_seg(t.GetLayer(), mm(s.x), mm(s.y), mm(e.x), mm(e.y), mm(t.GetWidth()) / 2 + infl(code), code)
    # Sperrflächen (Regelbereiche)
    for z in board.Zones():
        if z.GetIsRuleArea():
            bb = z.GetBoundingBox()
            x0, y0, x1, y1 = mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())
            for l in LAYERS:
                for j in range(int(y0 / G), int(y1 / G) + 1):
                    for i in range(int(x0 / G), int(x1 / G) + 1):
                        if z.HitTestForEdge(V(i * G, j * G), 0) or z.Outline().Contains(V(i * G, j * G)):
                            k = j * g.nx + i
                            if g.occ[l][k] == 0:
                                g.occ[l][k] = -1
    return g


def route(g, net, starts, goals, half_w):
    """A* über (Lage, i, j). starts/goals: Mengen von (l, i, j). Gibt Zellpfad zurück."""
    nx = g.nx
    need = int(math.ceil((half_w + ROUTE_EXTRA) / G))   # eigene halbe Bahnbreite + Klassenzuschlag

    def free(l, i, j):
        occ = g.occ[l]
        for dj in range(-need, need + 1):
            jj = j + dj
            if jj < 0 or jj >= g.ny:
                return False
            for di in range(-need, need + 1):
                ii = i + di
                if ii < 0 or ii >= nx:
                    return False
                c = occ[jj * nx + ii]
                if c != 0 and c != net:
                    return False
        return True

    via_need = int(math.ceil((VIA_D / 2 + 0.05 + ROUTE_EXTRA) / G))

    def via_ok(i, j):
        for l in LAYERS:
            occ = g.occ[l]
            for dj in range(-via_need, via_need + 1):
                for di in range(-via_need, via_need + 1):
                    if di * di + dj * dj > via_need * via_need:
                        continue
                    ii, jj = i + di, j + dj
                    if not (0 <= ii < nx and 0 <= jj < g.ny):
                        return False
                    c = occ[jj * nx + ii]
                    if c != 0 and c != net:
                        return False
        return True

    gx = [k[1] for k in goals]; gy = [k[2] for k in goals]
    cgx, cgy = sum(gx) / len(gx), sum(gy) / len(gy)

    def h(i, j):
        return math.hypot(i - cgx, j - cgy) * 0.9

    openq = []
    best = {}
    prev = {}
    for s in starts:
        best[s] = 0.0
        heapq.heappush(openq, (h(s[1], s[2]), 0.0, s))
    goal_set = set(goals)
    steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
    n_exp = 0
    while openq:
        f, c, cur = heapq.heappop(openq)
        if c > best.get(cur, 1e18):
            continue
        if cur in goal_set:
            path = [cur]
            while cur in prev:
                cur = prev[cur]
                path.append(cur)
            return path[::-1]
        n_exp += 1
        if n_exp > int(os.environ.get("MAZE_MAXEXP", "2500000")):
            return None
        l, i, j = cur
        li = LAYERS.index(l)
        for di, dj, w in steps:
            nb = (l, i + di, j + dj)
            if not free(l, i + di, j + dj):
                continue
            nc = c + w + (0.3 if li == 1 else 0.0)        # Innenlage leicht teurer
            if nc < best.get(nb, 1e18):
                best[nb] = nc
                prev[nb] = cur
                heapq.heappush(openq, (nc + h(i + di, j + dj), nc, nb))
        if via_ok(i, j):
            for l2 in LAYERS:
                if l2 == l:
                    continue
                nb = (l2, i, j)
                nc = c + VIA_COST
                if nc < best.get(nb, 1e18):
                    best[nb] = nc
                    prev[nb] = cur
                    heapq.heappush(openq, (nc + h(i, j), nc, nb))
    return None


def item_cells(g, board, desc_pos, net, layers_hint):
    """Zellen des Kupfers des Netzes an der gemeldeten Position (Pad oder Leiterbahn)."""
    x, y = desc_pos
    cells = set()
    best = None
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() != net:
                continue
            p = pad.GetPosition()
            d = math.hypot(mm(p.x) - x, mm(p.y) - y)
            if best is None or d < best[0]:
                best = (d, ("pad", pad))
    for t in board.GetTracks():
        if t.GetNetCode() != net:
            continue
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            d = math.hypot(mm(p.x) - x, mm(p.y) - y)
        else:
            s, e = t.GetStart(), t.GetEnd()
            d = min(math.hypot(mm(s.x) - x, mm(s.y) - y), math.hypot(mm(e.x) - x, mm(e.y) - y))
        if best is None or d < best[0]:
            best = (d, ("trk", t))
    kind, it = best[1]
    if kind == "pad":
        x0, y0, x1, y1 = pad_shapes(it)
        for l in LAYERS:
            if it.IsOnLayer(l):
                for j in range(int(math.ceil(y0 / G)), int(y1 / G) + 1):
                    for i in range(int(math.ceil(x0 / G)), int(x1 / G) + 1):
                        cells.add((l, i, j))
    elif it.GetClass() == "PCB_VIA":
        p = it.GetPosition()
        for l in LAYERS:
            cells.add((l, int(round(mm(p.x) / G)), int(round(mm(p.y) / G))))
    else:
        s, e = it.GetStart(), it.GetEnd()
        n = max(1, int(math.hypot(mm(e.x - s.x), mm(e.y - s.y)) / G))
        for k in range(n + 1):
            px = mm(s.x) + (mm(e.x) - mm(s.x)) * k / n
            py = mm(s.y) + (mm(e.y) - mm(s.y)) * k / n
            cells.add((it.GetLayer(), int(round(px / G)), int(round(py / G))))

    def anchor(x, y):
        if kind == "pad" or it.GetClass() == "PCB_VIA":
            p = it.GetPosition()
            return mm(p.x), mm(p.y)
        s, e = it.GetStart(), it.GetEnd()
        sx, sy, ex, ey = mm(s.x), mm(s.y), mm(e.x), mm(e.y)
        dx, dy = ex - sx, ey - sy
        L2 = dx * dx + dy * dy
        tt = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - sx) * dx + (y - sy) * dy) / L2))
        return sx + tt * dx, sy + tt * dy
    return cells, anchor


def commit(board, g, path, netinfo, width, anchor_a=None, anchor_b=None):
    """Zellpfad -> Leiterbahnen/Vias, dabei gerade Stücke zusammenfassen.
    Start und Ende bekommen einen Stummel zum exakten Anschlusspunkt (Pad-Mitte bzw. Bahn)."""
    code = netinfo.GetNetCode()
    pts = [(l, i * G, j * G) for (l, i, j) in path]
    if anchor_a:
        ax, ay = anchor_a(pts[0][1], pts[0][2])
        if abs(ax - pts[0][1]) > 1e-4 or abs(ay - pts[0][2]) > 1e-4:
            pts.insert(0, (pts[0][0], ax, ay))
    if anchor_b:
        bx, by = anchor_b(pts[-1][1], pts[-1][2])
        if abs(bx - pts[-1][1]) > 1e-4 or abs(by - pts[-1][2]) > 1e-4:
            pts.append((pts[-1][0], bx, by))
    segs = []
    k = 0
    while k < len(pts) - 1:
        l, x, y = pts[k]
        if pts[k + 1][0] != l:          # Lagenwechsel -> Via
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(V(x, y)); v.SetWidth(pcbnew.FromMM(VIA_D)); v.SetDrill(pcbnew.FromMM(VIA_DRILL))
            v.SetNet(netinfo); board.Add(v)
            for ll in LAYERS:
                g.mark_disk(ll, x, y, VIA_D / 2 + infl(code), code)
            k += 1
            continue
        # gerade Strecke so weit wie möglich in gleicher Richtung
        m = k + 1
        ddx, ddy = round((pts[m][1] - x) / G), round((pts[m][2] - y) / G)
        while m + 1 < len(pts) and pts[m + 1][0] == l and round((pts[m + 1][1] - pts[m][1]) / G) == ddx \
                and round((pts[m + 1][2] - pts[m][2]) / G) == ddy:
            m += 1
        segs.append((l, x, y, pts[m][1], pts[m][2]))
        k = m
    for l, x1, y1, x2, y2 in segs:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(x1, y1)); t.SetEnd(V(x2, y2)); t.SetLayer(l)
        t.SetWidth(pcbnew.FromMM(width)); t.SetNet(netinfo)
        board.Add(t)
        g.mark_seg(l, x1, y1, x2, y2, width / 2 + infl(code), code)
    return len(segs)


def fanout(g, code, start_cells, own_box, max_cost=40):
    """Kürzester Weg von den Pad-Zellen zu einer Stelle, an der ein Via Platz hat (Dijkstra)."""
    nx = g.nx
    via_need = int(math.ceil((VIA_D / 2 + 0.05 + ROUTE_EXTRA) / G))

    def free(l, i, j):
        if not (1 <= i < nx - 1 and 1 <= j < g.ny - 1):
            return False
        occ = g.occ[l]
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                c = occ[(j + dj) * nx + i + di]
                if c != 0 and c != code:
                    return False
        return True

    def via_ok(i, j):
        x, y = i * G, j * G
        if own_box[0] - 0.2 <= x <= own_box[2] + 0.2 and own_box[1] - 0.2 <= y <= own_box[3] + 0.2:
            return False                       # kein Via im Pad
        for l in LAYERS:
            occ = g.occ[l]
            for dj in range(-via_need, via_need + 1):
                for di in range(-via_need, via_need + 1):
                    if di * di + dj * dj > via_need * via_need:
                        continue
                    ii, jj = i + di, j + dj
                    if not (0 <= ii < nx and 0 <= jj < g.ny):
                        return False
                    c = occ[jj * nx + ii]
                    if c != 0 and c != code:
                        return False
        return True

    best, prev, q = {}, {}, []
    for s in start_cells:
        best[s] = 0.0
        heapq.heappush(q, (0.0, s))
    while q:
        c, cur = heapq.heappop(q)
        if c > best.get(cur, 1e18) or c > max_cost:
            continue
        l, i, j = cur
        if via_ok(i, j):
            path = [cur]
            while cur in prev:
                cur = prev[cur]
                path.append(cur)
            path = path[::-1]
            other = LAYERS[1] if l != LAYERS[1] else LAYERS[0]
            return path + [(other, i, j)]
        for di, dj, w in ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                          (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)):
            nb = (l, i + di, j + dj)
            if free(*nb) and c + w < best.get(nb, 1e18):
                best[nb] = c + w
                prev[nb] = cur
                heapq.heappush(q, (c + w, nb))
    return None


def main_fanout(drc_path, netnames):
    """Für offene Pads der genannten Netze (Ebenen-Netze) ein Via in der Nähe setzen."""
    import re
    drc = json.load(open(drc_path, encoding="utf-8"))
    board = pcbnew.LoadBoard(PCB)
    bb = board.GetBoardEdgesBoundingBox()
    g = build_grid(board, mm(bb.GetRight()), mm(bb.GetBottom()), {})
    seen = set()
    ok = bad = 0
    for v in drc["unconnected_items"]:
        for it in v["items"]:
            m = re.search(r"\[([^\]]+)\]", it["description"])
            if not m or m.group(1) not in netnames or not it["description"].startswith("Pad"):
                continue
            key = (round(it["pos"]["x"], 2), round(it["pos"]["y"], 2))
            if key in seen:
                continue
            seen.add(key)
            ni = board.FindNet(m.group(1))
            code = ni.GetNetCode()
            cells, anc = item_cells(g, board, (it["pos"]["x"], it["pos"]["y"]), code, None)
            cells = {c for c in cells if c[0] == pcbnew.F_Cu} or cells
            xs = [c[1] * G for c in cells]; ys = [c[2] * G for c in cells]
            path = fanout(g, code, cells, (min(xs), min(ys), max(xs), max(ys)))
            if path:
                commit(board, g, path, ni, 0.25 if m.group(1) == "GND" else 0.3, anc, None)
                ok += 1
            else:
                bad += 1
                print("  kein Platz für Via:", it["description"][:60], key)
    board.Save(PCB)
    print(f"Fanout: {ok} Vias gesetzt, {bad} ohne Platz")


# --------------------------------------------------------------------------- Aufreißen und neu verlegen
def route_soft(g, gh, net, starts, goals, half_w, penalty=40.0):
    """Wie route(), aber fremde Leiterbahnen/Vias (nur in g, nicht in gh) sind gegen Aufpreis passierbar."""
    nx = g.nx
    need = int(math.ceil((half_w + ROUTE_EXTRA) / G))
    via_need = int(math.ceil((VIA_D / 2 + 0.05 + ROUTE_EXTRA) / G))

    def cost_cell(l, i, j):
        soft = False
        occ, hard = g.occ[l], gh.occ[l]
        for dj in range(-need, need + 1):
            jj = j + dj
            if jj < 0 or jj >= g.ny:
                return None
            for di in range(-need, need + 1):
                ii = i + di
                if ii < 0 or ii >= nx:
                    return None
                k = jj * nx + ii
                h = hard[k]
                if h != 0 and h != net:
                    return None
                c = occ[k]
                if c != 0 and c != net:
                    soft = True
        return penalty if soft else 0.0

    def via_cost(i, j):
        soft = False
        for l in LAYERS:
            occ, hard = g.occ[l], gh.occ[l]
            for dj in range(-via_need, via_need + 1):
                for di in range(-via_need, via_need + 1):
                    if di * di + dj * dj > via_need * via_need:
                        continue
                    ii, jj = i + di, j + dj
                    if not (0 <= ii < nx and 0 <= jj < g.ny):
                        return None
                    k = jj * nx + ii
                    h = hard[k]
                    if h != 0 and h != net:
                        return None
                    c = occ[k]
                    if c != 0 and c != net:
                        soft = True
        return VIA_COST + (penalty * 3 if soft else 0.0)

    gx = [k[1] for k in goals]; gy = [k[2] for k in goals]
    cgx, cgy = sum(gx) / len(gx), sum(gy) / len(gy)
    openq, best, prev = [], {}, {}
    for s in starts:
        best[s] = 0.0
        heapq.heappush(openq, (math.hypot(s[1] - cgx, s[2] - cgy), 0.0, s))
    goal_set = set(goals)
    steps = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
    n_exp = 0
    while openq:
        f, c, cur = heapq.heappop(openq)
        if c > best.get(cur, 1e18):
            continue
        if cur in goal_set:
            path = [cur]
            while cur in prev:
                cur = prev[cur]
                path.append(cur)
            return path[::-1]
        n_exp += 1
        if n_exp > 3_000_000:
            return None
        l, i, j = cur
        for di, dj, w in steps:
            extra = cost_cell(l, i + di, j + dj)
            if extra is None:
                continue
            nb = (l, i + di, j + dj)
            nc = c + w + extra + (0.3 if l == LAYERS[1] else 0.0)
            if nc < best.get(nb, 1e18):
                best[nb] = nc
                prev[nb] = cur
                heapq.heappush(openq, (nc + math.hypot(i + di - cgx, j + dj - cgy) * 0.9, nc, nb))
        vc = via_cost(i, j)
        if vc is not None:
            for l2 in LAYERS:
                if l2 != l:
                    nb = (l2, i, j)
                    nc = c + vc
                    if nc < best.get(nb, 1e18):
                        best[nb] = nc
                        prev[nb] = cur
                        heapq.heappush(openq, (nc + math.hypot(i - cgx, j - cgy) * 0.9, nc, nb))
    return None


def seg_dist(a, b, c, d):
    """Kleinster Abstand zweier Strecken ab und cd (Punkte als (x, y))."""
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


def victims(board, net, path, width):
    """Fremde, nicht gesperrte Leiterbahnen/Vias, die dem neuen Pfad im Weg sind."""
    segs, vias = [], []
    pts = [(l, i * G, j * G) for (l, i, j) in path]
    for (l1, x1, y1), (l2, x2, y2) in zip(pts, pts[1:]):
        if l1 == l2:
            segs.append((l1, (x1, y1), (x2, y2)))
        else:
            vias.append((x1, y1))
    out = []
    for t in board.GetTracks():
        if t.GetNetCode() == net or t.IsLocked() or t.GetNetClassName() == "PoE":
            continue
        cl = max(infl(t.GetNetCode()), CLEAR + ROUTE_EXTRA)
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


def main_ripup(drc_path, nets_filter):
    import re
    drc = json.load(open(drc_path, encoding="utf-8"))
    board = pcbnew.LoadBoard(PCB)
    bb = board.GetBoardEdgesBoundingBox()
    w, h = mm(bb.GetRight()), mm(bb.GetBottom())
    print("Hindernisse ohne Leiterbahnen ...", flush=True)
    gh = build_grid(board, w, h, {}, with_tracks=False)
    ripped = set()
    done = fail = 0
    for v in drc["unconnected_items"]:
        a, b = v["items"][0], v["items"][1]
        m = re.search(r"\[([^\]]+)\]", a["description"])
        if not m or m.group(1) == "GND" or (nets_filter and m.group(1) not in nets_filter):
            continue
        name = m.group(1)
        ni = board.FindNet(name)
        if ni.GetNetClassName() == "PoE":
            continue
        width = float(os.environ.get("MAZE_POWER_W", "0.4")) if ni.GetNetClassName() == "Power" else 0.127
        global ROUTE_EXTRA
        ROUTE_EXTRA = max(0.0, CLS.get(ni.GetNetClassName(), 0.127) - 0.127)
        g = build_grid(board, w, h, {})          # aktueller Stand (nach vorigen Änderungen)
        code = ni.GetNetCode()
        sa, anc_a = item_cells(g, board, (a["pos"]["x"], a["pos"]["y"]), code, None)
        sb, anc_b = item_cells(g, board, (b["pos"]["x"], b["pos"]["y"]), code, None)
        path = route_soft(g, gh, code, sa, sb, width / 2)   # freie Wege sind ohnehin am billigsten
        if path:
            vs = victims(board, code, path, width)
            for t in vs:
                ripped.add(t.GetNetname())
                board.Remove(t)
            if vs:
                print(f"  {name}: {len(vs)} fremde Bahnen/Vias entfernt", flush=True)
        if path:
            commit(board, g, path, ni, width, anc_a, anc_b)
            done += 1
            print(f"  geroutet {name}", flush=True)
        else:
            fail += 1
            print(f"  NICHT geroutet {name}", flush=True)
    board.Save(PCB)
    print(f"fertig: {done} geroutet, {fail} offen; neu zu verlegen: {', '.join(sorted(ripped))}")


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--ripup":
        main_ripup(sys.argv[2], set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None)
        return
    if len(sys.argv) > 2 and sys.argv[1] == "--fanout":
        main_fanout(sys.argv[2], set(sys.argv[3].split(",")))
        return
    drc = json.load(open(sys.argv[1], encoding="utf-8"))
    board = pcbnew.LoadBoard(PCB)
    bb = board.GetBoardEdgesBoundingBox()
    w, h = mm(bb.GetRight()), mm(bb.GetBottom())
    print("Raster aufbauen ...", flush=True)
    g = build_grid(board, w, h, {})
    done = fail = 0
    import re
    for v in drc["unconnected_items"]:
        a, b = v["items"][0], v["items"][1]
        m = re.search(r"\[([^\]]+)\]", a["description"])
        if not m:
            continue
        name = m.group(1)
        if name == "GND":
            continue
        only = os.environ.get("MAZE_NETS")
        if only and name not in only.split(","):
            continue
        ni = board.FindNet(name)
        width = float(os.environ.get("MAZE_POWER_W", "0.4")) if ni.GetNetClassName() == "Power" else 0.127
        global ROUTE_EXTRA
        ROUTE_EXTRA = max(0.0, CLS.get(ni.GetNetClassName(), 0.127) - 0.127)
        if ni.GetNetClassName() == "PoE":
            continue
        code = ni.GetNetCode()
        sa, anc_a = item_cells(g, board, (a["pos"]["x"], a["pos"]["y"]), code, None)
        sb, anc_b = item_cells(g, board, (b["pos"]["x"], b["pos"]["y"]), code, None)
        path = route(g, code, sa, sb, width / 2) if sa and sb else None
        if path:
            n = commit(board, g, path, ni, width, anc_a, anc_b)
            done += 1
            print(f"  geroutet {name}: {n} Segmente", flush=True)
        else:
            fail += 1
            print(f"  NICHT geroutet {name} ({a['pos']['x']:.1f},{a['pos']['y']:.1f}) -> ({b['pos']['x']:.1f},{b['pos']['y']:.1f})", flush=True)
    board.Save(PCB)
    print(f"fertig: {done} geroutet, {fail} offen")


if __name__ == "__main__":
    main()
