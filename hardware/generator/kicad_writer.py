"""Turns a part/net description into a hierarchical KiCad 10 schematic.

Every pin gets a short wire stub and a net label (local, global or power symbol),
unconnected pins get a no-connect flag. Parts are packed into titled groups.
"""
import json
import math
import os
import uuid

from sexpr import SymbolLibs, find, findall, pins_of, body_bbox, prop, q, ser, unq

GRID = 1.27
STUB = 2.54
CHAR_W = 1.15            # approx. width of one character at 1.27 mm text size
PAGES = [("A4", 297.0, 210.0), ("A3", 420.0, 297.0), ("A2", 594.0, 420.0), ("A1", 841.0, 594.0)]
MARGIN = 15.0
BOTTOM_RESERVE = 42.0    # title block area

NS = uuid.UUID("6d1f6a3e-2b7a-4c1e-9b8e-5e2f1c0a7d11")


def uid(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def f(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def snap(v, g=2.54):
    return round(v / g) * g


def snap_up(v, g=2.54):
    return math.ceil(v / g - 1e-9) * g


def font(size=1.27, bold=False):
    n = ["font", ["size", f(size), f(size)]]
    if bold:
        n.append(["bold", "yes"])
    return n


def effects(size=1.27, justify=None, hide=False, bold=False):
    e = ["effects", font(size, bold)]
    if justify:
        e.append(["justify"] + justify.split())
    if hide:
        e.append(["hide", "yes"])
    return e


class Part:
    def __init__(self, ref, lib_id, value, pins, group, footprint=None, lcsc=None, mpn=None,
                 dnp=False, note=None, fields=None):
        self.ref, self.lib_id, self.value, self.pins = ref, lib_id, value, dict(pins)
        self.group, self.footprint, self.lcsc, self.mpn = group, footprint, lcsc, mpn
        self.dnp, self.note, self.fields = dnp, note, dict(fields or {})
        self.in_bom = True
        self.sheet = None


class Design:
    def __init__(self, project, symdir, custom_lib_nodes, power_nets):
        self.project = project
        self.custom = {unq(n[1]): n for n in custom_lib_nodes}
        root = ["kicad_symbol_lib"] + list(custom_lib_nodes)
        self.libs = SymbolLibs(symdir, extra={"Sendspin": root})
        self.power_nets = power_nets          # net name -> power lib symbol name
        self.sheets = []                      # dicts
        self.root_parts = []
        self.root_texts = []
        self.title = {}

    def sheet(self, name, file, title, groups):
        s = dict(name=name, file=file, title=title, groups=groups, parts=[], texts=[])
        self.sheets.append(s)
        return s

    def add(self, sheet, part):
        part.sheet = sheet["name"] if sheet else None
        (sheet["parts"] if sheet else self.root_parts).append(part)
        return part

    # ------------------------------------------------------------------ helpers
    def symbol(self, lib_id):
        lib, name = lib_id.split(":", 1)
        return self.libs.get(lib, name)

    def all_parts(self):
        out = list(self.root_parts)
        for s in self.sheets:
            out += s["parts"]
        return out

    def check(self):
        refs = {}
        for p in self.all_parts():
            if p.ref in refs:
                raise SystemExit(f"duplicate reference {p.ref}")
            refs[p.ref] = p
            sym = self.symbol(p.lib_id)
            pins = pins_of(sym)
            numbers = {pp["number"] for pp in pins}
            for n in p.pins:
                if n not in numbers:
                    raise SystemExit(f"{p.ref}: pin {n} does not exist in {p.lib_id}")
            pos = {}
            for pp in pins:
                pos.setdefault((pp["x"], pp["y"]), []).append(pp)
            for pp in pins:
                if pp["hidden"]:
                    continue
                if pp["type"] == "no_connect":
                    continue
                if pp["number"] not in p.pins:
                    raise SystemExit(f"{p.ref} ({p.lib_id}): visible pin {pp['number']} {pp['name']} unassigned")
            for key, group in pos.items():
                nets = {p.pins.get(pp["number"], "__unset__") for pp in group if pp["number"] in p.pins}
                if len(nets) > 1:
                    raise SystemExit(f"{p.ref}: stacked pins {[g['number'] for g in group]} have different nets {nets}")

    def nets(self):
        """net -> list of (part, pin dict)"""
        out = {}
        for p in self.all_parts():
            for pp in pins_of(self.symbol(p.lib_id)):
                n = p.pins.get(pp["number"])
                if n is None:
                    # hidden stacked pins inherit the net of their visible partner
                    for o in pins_of(self.symbol(p.lib_id)):
                        if (o["x"], o["y"]) == (pp["x"], pp["y"]) and o["number"] in p.pins:
                            n = p.pins[o["number"]]
                            break
                if n and n != "NC":
                    out.setdefault(n, []).append((p, pp))
        return out


# ---------------------------------------------------------------------- geometry
OUTWARD = {0.0: (-1, 0), 90.0: (0, 1), 180.0: (1, 0), 270.0: (0, -1)}   # screen coords (y down)
LABEL_ANGLE = {(-1, 0): 180, (1, 0): 0, (0, -1): 90, (0, 1): 270}


def label_len(name, kind):
    n = len(name) * CHAR_W
    if kind == "global":
        n += 3.0
    if kind == "power":
        n = 3.5 + len(name) * CHAR_W
    return n


class Layout:
    def __init__(self, design):
        self.d = design

    def part_geometry(self, part, net_kind):
        """Returns (bbox, items) relative to the symbol origin (screen coords, y down).

        items: dicts with kind in nc | wire | junction | power | local | global.
        Neighbouring pins on one edge with the same power net share one power symbol.
        """
        sym = self.d.symbol(part.lib_id)
        pins = pins_of(sym)
        x0, y0, x1, y1 = body_bbox(sym)
        box = [x0, -y1, x1, -y0]
        ends = {}
        for pp in pins:
            key = (pp["x"], pp["y"])
            if key in ends:
                if not pp["hidden"]:
                    ends[key] = pp
                continue
            ends[key] = pp
        conns = []
        for key, pp in ends.items():
            net = part.pins.get(pp["number"])
            if net is None:
                for o in pins:
                    if (o["x"], o["y"]) == key and o["number"] in part.pins:
                        net = part.pins[o["number"]]
                        break
            if net is None:
                continue          # hidden no-connect type pins
            o = OUTWARD[pp["angle"] % 360]
            conns.append(dict(net=net, x=pp["x"], y=-pp["y"], o=o, pin=pp))
        items = []
        # edges: pins sharing outward direction and the edge coordinate
        edges = {}
        for c in conns:
            ek = (c["o"], c["x"] if c["o"][0] != 0 else c["y"])
            edges.setdefault(ek, []).append(c)
        for (o, _), lst in edges.items():
            along = (lambda c: c["y"]) if o[0] != 0 else (lambda c: c["x"])
            lst.sort(key=along)
            # runs of the same power net
            runs, cur = [], []
            for c in lst:
                if cur and c["net"] == cur[-1]["net"] and net_kind(c["net"]) == "power" and c["net"] != "NC":
                    cur.append(c)
                else:
                    if cur:
                        runs.append(cur)
                    cur = [c]
            if cur:
                runs.append(cur)
            last_text = None      # (lo, hi, level) of previous vertical power text on this edge
            for run in runs:
                c0 = run[0]
                net = c0["net"]
                if net == "NC":
                    for c in run:
                        items.append(dict(kind="nc", x=c["x"], y=c["y"]))
                    continue
                kind = net_kind(net)
                stub = STUB
                if kind == "power" and o[1] != 0:
                    half = len(net) * CHAR_W / 2 + 0.6
                    lo, hi = c0["x"] - half, c0["x"] + half
                    level = 0
                    if last_text and lo < last_text[1]:
                        level = 0 if last_text[2] else 1
                    stub = STUB + 3.81 * level
                    last_text = (lo, hi, level)
                ends_xy = []
                for c in run:
                    ex, ey = c["x"] + o[0] * stub, c["y"] + o[1] * stub
                    items.append(dict(kind="wire", x1=c["x"], y1=c["y"], x2=ex, y2=ey, key=c["pin"]["number"]))
                    ends_xy.append((ex, ey))
                for i in range(len(ends_xy) - 1):
                    (ax, ay), (bx, by) = ends_xy[i], ends_xy[i + 1]
                    items.append(dict(kind="wire", x1=ax, y1=ay, x2=bx, y2=by, key=f"j{run[i]['pin']['number']}"))
                    if i > 0:
                        items.append(dict(kind="junction", x=ax, y=ay))
                lx, ly = ends_xy[0]
                items.append(dict(kind=kind, net=net, lx=lx, ly=ly, o=o, pin=c0["pin"]))
                ln = label_len(net, kind)
                if kind == "power":
                    if o[1] != 0:
                        half = len(net) * CHAR_W / 2 + 0.6
                        pts = [(lx - half, ly + o[1] * 6.0), (lx + half, ly + o[1] * 6.0)]
                    else:
                        pts = [(lx + o[0] * (3.0 + ln), ly - 1.6), (lx + o[0] * (3.0 + ln), ly + 1.6)]
                else:
                    if o[1] != 0:
                        pts = [(lx - 1.0, ly + o[1] * ln), (lx + 1.0, ly + o[1] * ln)]
                    else:
                        pts = [(lx + o[0] * ln, ly - 1.0), (lx + o[0] * ln, ly + 1.0)]
                pts += ends_xy
                for (px, py) in pts:
                    box[0] = min(box[0], px); box[2] = max(box[2], px)
                    box[1] = min(box[1], py); box[3] = max(box[3], py)
        # room for reference/value text
        pcount = len({(p["x"], p["y"]) for p in pins})
        if pcount <= 2:
            box[2] += 7.0
        else:
            box[1] -= 3.0; box[3] += 3.0
        box = [box[0] - 1.27, box[1] - 1.27, box[2] + 1.27, box[3] + 1.27]
        return box, items


# ---------------------------------------------------------------------- writer
class Writer:
    def __init__(self, design, outdir):
        self.d = design
        self.out = outdir
        self.root_uuid = uid("root", design.project)
        self.pwr_count = 0
        self.flg_count = 0
        nets = design.nets()
        self.net_sheets = {}
        for net, users in nets.items():
            self.net_sheets[net] = {p.sheet for p, _ in users}
        self.nets = nets

    def net_kind(self, net):
        # Einheitlich globale Labels: deren Rahmen liegt mittig auf der Leitung und kollidiert
        # nicht mit Nachbarpins (lokale Labels stehen über der Leitung). Netznamen sind eindeutig.
        if net in self.d.power_nets:
            return "power"
        return "global"

    # ---------------------------------------------------------------- nodes
    def lib_node(self, lib_id):
        sym = self.d.symbol(lib_id)
        sym[1] = q(lib_id)
        return sym

    def prop_nodes(self, sym, values, X, Y, rot=0, extra_hidden=None):
        out = []
        th = math.radians(rot)
        for p in findall(sym, "property"):
            name = unq(p[1])
            if name.startswith("ki_"):
                continue
            at = find(p, "at")
            px, py = float(at[1]), float(at[2])
            rx = px * math.cos(th) - py * math.sin(th)
            ry = px * math.sin(th) + py * math.cos(th)
            eff = find(p, "effects")
            hide = find(p, "hide") is not None and find(p, "hide")[1] == "yes"
            node = ["property", q(name), q(values.get(name, unq(p[2]))), ["at", f(X + rx), f(Y - ry), at[3] if len(at) > 3 else "0"]]
            if hide:
                node.append(["hide", "yes"])
            node.append(eff if eff else effects())
            out.append(node)
        for k, v in (extra_hidden or {}).items():
            out.append(["property", q(k), q(v), ["at", f(X), f(Y), "0"], ["hide", "yes"], effects()])
        return out

    def symbol_instance(self, lib_id, X, Y, rot, ref, values, path, extra=None, dnp=False, in_bom=True, key=None):
        sym = self.d.symbol(lib_id)
        values = dict(values)
        values["Reference"] = ref
        lib_bom = find(sym, "in_bom")
        if lib_bom is not None and lib_bom[1] == "no":
            in_bom = False          # z. B. Testpunkte, Befestigungslöcher
        node = ["symbol", ["lib_id", q(lib_id)], ["at", f(X), f(Y), str(int(rot))], ["unit", "1"],
                ["exclude_from_sim", "no"], ["in_bom", "yes" if in_bom else "no"], ["on_board", "yes"],
                ["dnp", "yes" if dnp else "no"], ["uuid", q(uid("sym", key or ref, path))]]
        node += self.prop_nodes(sym, values, X, Y, rot, extra)
        for pp in pins_of(sym):
            node.append(["pin", q(pp["number"]), ["uuid", q(uid("pin", key or ref, pp["number"], path))]])
        node.append(["instances", ["project", q(self.d.project), ["path", q(path), ["reference", q(ref)], ["unit", "1"]]]])
        return node

    def power_symbol(self, net, x, y, o, path):
        libname = self.d.power_nets[net]
        lib_id = "power:" + libname
        sym = self.d.symbol(lib_id)
        bx0, by0, bx1, by1 = body_bbox(sym)
        ground = by1 <= 0.01          # graphic below origin
        if ground:
            rot = {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[o]
        else:
            rot = {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[o]
        self.pwr_count += 1
        ref = f"#PWR{self.pwr_count:03d}"
        node = self.symbol_instance(lib_id, x, y, rot, ref, {"Value": net}, path, key=f"pwr{self.pwr_count}")
        # Wert hinter das Symbol setzen, immer waagerecht. Feldwinkel sind relativ zur
        # Symboldrehung: bei 90/270 Grad ergibt Feldwinkel 90 waagerechten Text.
        for p in findall(node, "property"):
            if unq(p[1]) in ("Value", "Reference"):
                at = find(p, "at")
                eff = find(p, "effects")
                for j in findall(eff, "justify"):
                    eff.remove(j)
                if o[1] != 0:
                    at[1:] = [f(x), f(y + o[1] * (4.6 if o[1] > 0 else 3.8)), "0"]
                else:
                    at[1:] = [f(x + o[0] * (3.4 + len(net) * CHAR_W / 2)), f(y), "90"]
        return node

    def flag_symbol(self, x, y, path):
        self.flg_count += 1
        ref = f"#FLG{self.flg_count:03d}"
        return self.symbol_instance("power:PWR_FLAG", x, y, 0, ref, {}, path, key=f"flg{self.flg_count}")

    def wire(self, x1, y1, x2, y2, key):
        return ["wire", ["pts", ["xy", f(x1), f(y1)], ["xy", f(x2), f(y2)]],
                ["stroke", ["width", "0"], ["type", "default"]], ["uuid", q(uid("wire", key))]]

    def label(self, kind, net, x, y, o, key, shape="passive"):
        ang = LABEL_ANGLE[o]
        if kind == "local":
            just = "left bottom" if ang in (0, 90) else "right bottom"
            return ["label", q(net), ["at", f(x), f(y), str(ang)], effects(justify=just), ["uuid", q(uid("lbl", key))]]
        just = "left" if ang in (0, 90) else "right"
        return ["global_label", q(net), ["shape", shape], ["at", f(x), f(y), str(ang)], ["fields_autoplaced", "yes"],
                effects(justify=just), ["uuid", q(uid("glbl", key))],
                ["property", q("Intersheetrefs"), q("${INTERSHEET_REFS}"), ["at", f(x), f(y), str(ang)],
                 ["hide", "yes"], effects(size=1.27, justify=just)]]

    def text(self, s, x, y, size=1.27, bold=False, key=None):
        return ["text", q(s), ["exclude_from_sim", "no"], ["at", f(x), f(y), "0"],
                effects(size=size, justify="left top", bold=bold), ["uuid", q(uid("txt", key or s[:40], x, y))]]

    def rect(self, x0, y0, x1, y1, key):
        return ["rectangle", ["start", f(x0), f(y0)], ["end", f(x1), f(y1)],
                ["stroke", ["width", "0.1524"], ["type", "dash"]], ["fill", ["type", "none"]], ["uuid", q(uid("rect", key))]]

    # ---------------------------------------------------------------- sheet
    def layout_sheet(self, sheet_name, parts, groups, path, flags):
        L = Layout(self.d)
        geo = {p.ref: L.part_geometry(p, self.net_kind) for p in parts}
        # group blocks: lay parts in rows
        blocks = []
        for gkey, gtitle, gnote, gwidth in groups:
            gparts = [p for p in parts if p.group == gkey]
            if gkey == "__flags__":
                gparts = []
            if not gparts and not (gkey == "__flags__" and flags):
                continue
            note_lines = gnote.split("\n") if gnote else []
            head = 6.0 + 2.6 * len(note_lines)
            x = 0.0; y = head; row_h = 0.0; placed = []; maxw = 0.0
            items = []
            if gkey == "__flags__":
                for i, net in enumerate(flags):
                    items.append(("flag", net, 12.7 * i))
                maxw = 12.7 * len(flags) + 5
                rows_h = 22.0
                blocks.append(dict(key=gkey, title=gtitle, notes=note_lines, parts=[], flags=items,
                                   w=max(maxw, len(gtitle) * 2.2 + 4), h=head + rows_h))
                continue
            # erstes Bauteil (meist der IC) links, die Kleinteile in Reihen daneben und darunter
            first = gparts[0]
            fbox = geo[first.ref][0]
            fw, fh = fbox[2] - fbox[0], fbox[3] - fbox[1]
            is_ic = len({(pp["x"], pp["y"]) for pp in pins_of(self.d.symbol(first.lib_id))}) > 4
            if is_ic:
                placed.append((first, -fbox[0], head - fbox[1]))
                region_x, main_bottom, rest = fw + 3.81, head + fh, gparts[1:]
                gwidth = max(gwidth, fw + 45)
                maxw = fw
            else:
                region_x, main_bottom, rest = 0.0, head, gparts
            row_start = region_x
            x, y, row_h = region_x, head, 0.0
            for p in rest:
                box, _ = geo[p.ref]
                w = box[2] - box[0]; h = box[3] - box[1]
                if x > row_start and x + w > gwidth:
                    y += row_h + 2.54; row_h = 0.0
                    row_start = region_x if y < main_bottom else 0.0
                    x = row_start
                placed.append((p, x - box[0], y - box[1]))
                x += w + 2.54
                row_h = max(row_h, h)
                maxw = max(maxw, x)
            # Notizen auf die Blockbreite umbrechen (mind. 110 mm) und Inhalt nach unten schieben
            wbox = max(maxw, len(gtitle) * 2.2 + 4, 110.0)
            maxc = int(wbox / 1.12)
            wrapped = []
            for line in (gnote.split("\n") if gnote else []):
                cur = ""
                for word in line.split(" "):
                    if cur and len(cur) + 1 + len(word) > maxc:
                        wrapped.append(cur); cur = word
                    else:
                        cur = (cur + " " + word) if cur else word
                if cur:
                    wrapped.append(cur)
            extra = 2.6 * (len(wrapped) - len(note_lines))
            placed = [(pp, rx, ry + extra) for pp, rx, ry in placed]
            blocks.append(dict(key=gkey, title=gtitle, notes=wrapped, parts=placed, flags=[],
                               w=max(maxw, len(gtitle) * 2.2 + 4, max([len(l) * 1.12 for l in wrapped] + [0])),
                               h=max(main_bottom, y + row_h) + 2.0 + extra))
        # pack blocks on the smallest page that fits
        for pname, pw, ph in PAGES:
            usable_w = pw - 2 * MARGIN
            usable_h = ph - MARGIN - BOTTOM_RESERVE
            cx, cy, shelf_h = 0.0, 0.0, 0.0
            pos = []
            ok = True
            for b in blocks:
                if b["w"] > usable_w:
                    ok = False
                    break
                if cx > 0 and cx + b["w"] > usable_w:
                    cx = 0.0; cy += shelf_h + 6.0; shelf_h = 0.0
                pos.append((b, cx, cy))
                cx += b["w"] + 6.0
                shelf_h = max(shelf_h, b["h"])
            if ok and cy + shelf_h <= usable_h:
                break
        items = []
        for b, bx, by in pos:
            ox = snap(MARGIN + bx); oy = snap(MARGIN + 8 + by)
            items.append(self.rect(ox - 2, oy - 2, ox + b["w"] + 1, oy + b["h"], f"{sheet_name}/{b['key']}"))
            items.append(self.text(b["title"], ox, oy - 0.5, size=1.8, bold=True, key=f"{sheet_name}/{b['key']}/t"))
            for i, line in enumerate(b["notes"]):
                items.append(self.text(line, ox, oy + 3.4 + 2.6 * i, size=1.27, key=f"{sheet_name}/{b['key']}/n{i}"))
            for p, rx, ry in b["parts"]:
                X = snap(ox + rx); Y = snap(oy + ry)
                items += self.emit_part(p, X, Y, geo[p.ref][1], path)
            for _, net, fx in b["flags"]:
                X = snap(ox + 4 + fx); Y = snap(oy + 12)
                items.append(self.flag_symbol(X, Y, path))
                items.append(self.wire(X, Y, X, Y + 5.08, f"{path}/flag/{net}"))
                kind = self.net_kind(net)
                if kind == "power":
                    items.append(self.power_symbol(net, X, Y + 5.08, (0, 1), path))
                else:
                    items.append(self.label(kind, net, X, Y + 5.08, (0, 1), f"{path}/flaglbl/{net}"))
        return pname, items

    def place_ic_fields(self, inst, p, X, Y):
        """Referenz links, Wert rechts der oberen Pins setzen, damit kein Text einen Pin kreuzt."""
        sym = self.d.symbol(p.lib_id)
        pins = pins_of(sym)
        if len({(pp["x"], pp["y"]) for pp in pins}) <= 4:
            return
        rects = []
        for sub in findall(sym, "symbol"):
            for g in findall(sub, "rectangle"):
                s, e = find(g, "start"), find(g, "end")
                rects.append((min(float(s[1]), float(e[1])), max(float(s[2]), float(e[2])),
                              max(float(s[1]), float(e[1]))))
        if not rects:
            return
        x0 = min(r[0] for r in rects); top = max(r[1] for r in rects); x1 = max(r[2] for r in rects)
        top_pins = [pp["x"] for pp in pins if pp["angle"] % 360 == 270.0 and not pp["hidden"]]
        y = Y - top - 1.27
        if top_pins:
            ref_x, ref_y, ref_j = X + min(top_pins) - 1.5, y, "right bottom"
            val_x, val_y, val_j = X + max(top_pins) + 1.5, y, "left bottom"
        else:
            # keine oberen Pins: Referenz und Wert übereinander über dem Gehäuse
            ref_x, ref_y, ref_j = X + x0, y - 2.54, "left bottom"
            val_x, val_y, val_j = X + x0, y, "left bottom"
        for node in findall(inst, "property"):
            name = unq(node[1])
            if name not in ("Reference", "Value"):
                continue
            at = find(node, "at")
            at[1:] = [f(ref_x if name == "Reference" else val_x), f(ref_y if name == "Reference" else val_y), "0"]
            eff = find(node, "effects")
            for j in findall(eff, "justify"):
                eff.remove(j)
            eff.append(["justify"] + (ref_j if name == "Reference" else val_j).split())

    def emit_part(self, p, X, Y, geo_items, path):
        out = []
        extra = {}
        if p.lcsc:
            extra["LCSC"] = p.lcsc
        if p.mpn:
            extra["MPN"] = p.mpn
        extra.update(p.fields)
        values = {"Value": p.value}
        if p.footprint:
            values["Footprint"] = p.footprint
        inst = self.symbol_instance(p.lib_id, X, Y, 0, p.ref, values, path, extra, dnp=p.dnp, in_bom=p.in_bom)
        self.place_ic_fields(inst, p, X, Y)
        out.append(inst)
        for it in geo_items:
            if it["kind"] == "nc":
                ex, ey = X + it["x"], Y + it["y"]
                out.append(["no_connect", ["at", f(ex), f(ey)], ["uuid", q(uid("nc", p.ref, ex, ey, path))]])
                continue
            if it["kind"] == "wire":
                out.append(self.wire(X + it["x1"], Y + it["y1"], X + it["x2"], Y + it["y2"], f"{path}/{p.ref}/{it['key']}"))
                continue
            if it["kind"] == "junction":
                jx, jy = X + it["x"], Y + it["y"]
                out.append(["junction", ["at", f(jx), f(jy)], ["diameter", "0"], ["color", "0", "0", "0", "0"],
                            ["uuid", q(uid("junc", p.ref, jx, jy, path))]])
                continue
            lx, ly = X + it["lx"], Y + it["ly"]
            key = f"{path}/{p.ref}/{it['pin']['number']}"
            if it["kind"] == "power":
                out.append(self.power_symbol(it["net"], lx, ly, it["o"], path))
            else:
                t = it["pin"]["type"]
                shape = {"input": "input", "output": "output", "bidirectional": "bidirectional",
                         "tri_state": "tri_state"}.get(t, "passive")
                out.append(self.label(it["kind"], it["net"], lx, ly, it["o"], key, shape))
        return out

    # ---------------------------------------------------------------- files
    def lib_symbols(self, lib_ids):
        return ["lib_symbols"] + [self.lib_node(l) for l in sorted(lib_ids)]

    def title_block(self, extra_comment=None):
        t = self.d.title
        tb = ["title_block", ["title", q(t["title"])], ["date", q(t["date"])], ["rev", q(t["rev"])],
              ["company", q(t.get("company", ""))]]
        comments = list(t.get("comments", []))
        if extra_comment:
            comments = [extra_comment] + comments
        for i, c in enumerate(comments[:4], 1):
            tb.append(["comment", str(i), q(c)])
        return tb

    def flags_needed(self):
        need = []
        for net, users in self.nets.items():
            types = [pp["type"] for _, pp in users]
            if net in self.d.power_nets:
                types.append("power_in")      # Power-Symbole selbst sind Power-Eingänge
            if "power_in" in types and "power_out" not in types:
                need.append(net)
        return need

    def write(self):
        os.makedirs(self.out, exist_ok=True)
        flags = self.flags_needed()
        flag_sheet = {}
        for net in flags:
            sheets = sorted(s for s in self.net_sheets[net] if s)
            flag_sheet.setdefault(sheets[0] if sheets else None, []).append(net)
        sheet_nodes = []
        for i, s in enumerate(self.d.sheets):
            suuid = uid("sheet", s["name"])
            path = f"/{self.root_uuid}/{suuid}"
            pname, items = self.layout_sheet(s["name"], s["parts"], s["groups"], path, flag_sheet.get(s["name"], []))
            libs = {p.lib_id for p in s["parts"]}
            libs |= {"power:" + unq(find(it, "lib_id")[1]).split(":")[1] for it in items
                     if it[0] == "symbol" and unq(find(it, "lib_id")[1]).startswith("power:")}
            doc = ["kicad_sch", ["version", "20250610"], ["generator", q("eeschema")], ["generator_version", q("10.0")],
                   ["uuid", q(uid("file", s["name"]))], ["paper", q(pname)],
                   self.title_block(s["title"]), self.lib_symbols(libs)] + items
            for t in s["texts"]:
                doc.append(self.text(t[0], t[1], t[2], size=t[3] if len(t) > 3 else 1.27))
            with open(os.path.join(self.out, s["file"]), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(ser(doc) + "\n")
            sheet_nodes.append((s, suuid, i + 2))
        # root sheet
        items = []
        x = 25.4
        for s, suuid, page in sheet_nodes:
            w, h = 45.72, 20.32
            items.append(["sheet", ["at", f(x), f(50.8)], ["size", f(w), f(h)], ["exclude_from_sim", "no"],
                          ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["fields_autoplaced", "yes"],
                          ["stroke", ["width", "0.1524"], ["type", "solid"]], ["fill", ["color", "0", "0", "0", "0.0000"]],
                          ["uuid", q(suuid)],
                          ["property", q("Sheetname"), q(s["name"]), ["at", f(x), f(50.0), "0"],
                           effects(justify="left bottom", bold=True)],
                          ["property", q("Sheetfile"), q(s["file"]), ["at", f(x), f(50.8 + h + 0.6), "0"],
                           effects(justify="left top")],
                          ["instances", ["project", q(self.d.project), ["path", q(f"/{self.root_uuid}"), ["page", q(str(page))]]]]])
            x += w + 12.7
        path = f"/{self.root_uuid}"
        mx = 25.4
        for p in self.d.root_parts:
            items.append(self.symbol_instance(p.lib_id, mx, 96.52, 0, p.ref, {"Value": p.value, "Footprint": p.footprint or ""},
                                              path, {}, dnp=p.dnp, in_bom=p.in_bom))
            mx += 12.7
        items.append(self.text("Befestigungslöcher (M3, nicht durchkontaktiert)", 20.32, 88.9, size=1.5, bold=True, key="root/mh"))
        for (txt, tx, ty, sz) in self.d.root_texts:
            items.append(self.text(txt, tx, ty, size=sz, key=f"root/{tx}/{ty}"))
        libs = {p.lib_id for p in self.d.root_parts}
        doc = ["kicad_sch", ["version", "20250610"], ["generator", q("eeschema")], ["generator_version", q("10.0")],
               ["uuid", q(self.root_uuid)], ["paper", q("A3")], self.title_block("Übersicht"),
               self.lib_symbols(libs)] + items + [["sheet_instances", ["path", q("/"), ["page", q("1")]]]]
        with open(os.path.join(self.out, self.d.project + ".kicad_sch"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(ser(doc) + "\n")
        # project-local symbol library + table
        lib = ["kicad_symbol_lib", ["version", "20241209"], ["generator", q("kicad_symbol_editor")],
               ["generator_version", q("10.0")]] + list(self.d.custom.values())
        with open(os.path.join(self.out, "Sendspin.kicad_sym"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(ser(lib) + "\n")
        with open(os.path.join(self.out, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write('(sym_lib_table\n\t(version 7)\n\t(lib (name "Sendspin")(type "KiCad")(uri "${KIPRJMOD}/Sendspin.kicad_sym")(options "")(descr "Projektbauteile"))\n)\n')
        # Projektdatei zusammenführen: Einstellungen anderer Werkzeuge (Netzklassen, Layout) bleiben erhalten
        pro_path = os.path.join(self.out, self.d.project + ".kicad_pro")
        pro = {}
        if os.path.exists(pro_path):
            with open(pro_path, encoding="utf-8") as fh:
                pro = json.load(fh)
        pro.setdefault("meta", {})["filename"] = self.d.project + ".kicad_pro"
        pro["meta"].setdefault("version", 3)
        pro["sheets"] = [[self.root_uuid, "Root"]] + [[u, s["name"]] for s, u, _ in sheet_nodes]
        pro.setdefault("text_variables", {})
        with open(pro_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(pro, fh, indent=2)
        return flags
