"""Minimal S-expression parser/serializer and KiCad symbol-library helpers."""
import copy
import os
import re

TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+')


def parse(text):
    stack = [[]]
    for m in TOKEN.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append([])
        elif t == ")":
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(t)
    return stack[0][0]


def ser(x, ind=0):
    if isinstance(x, str):
        return x
    head = []
    i = 0
    while i < len(x) and isinstance(x[i], str):
        head.append(x[i])
        i += 1
    rest = x[i:]
    if not rest:
        return "(" + " ".join(head) + ")"
    s = "(" + " ".join(head)
    for e in rest:
        if isinstance(e, str):
            s += " " + e
        else:
            s += "\n" + "\t" * (ind + 1) + ser(e, ind + 1)
    return s + "\n" + "\t" * ind + ")"


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def unq(s):
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s


def find(node, key):
    for e in node:
        if isinstance(e, list) and e and e[0] == key:
            return e
    return None


def findall(node, key):
    return [e for e in node if isinstance(e, list) and e and e[0] == key]


def prop(node, name):
    for p in findall(node, "property"):
        if unq(p[1]) == name:
            return p
    return None


class SymbolLibs:
    def __init__(self, sysdir, extra=None):
        self.sysdir = sysdir
        self.extra = extra or {}  # lib name -> parsed root
        self.cache = {}

    def _root(self, lib):
        if lib in self.extra:
            return self.extra[lib]
        if lib not in self.cache:
            path = os.path.join(self.sysdir, lib + ".kicad_sym")
            with open(path, encoding="utf-8") as f:
                self.cache[lib] = parse(f.read())
        return self.cache[lib]

    def get(self, lib, name):
        """Return a flattened deep copy of the symbol (unqualified name)."""
        root = self._root(lib)
        sym = None
        for e in root:
            if isinstance(e, list) and e and e[0] == "symbol" and unq(e[1]) == name:
                sym = e
                break
        if sym is None:
            raise KeyError(f"{lib}:{name}")
        ext = find(sym, "extends")
        if not ext:
            return copy.deepcopy(sym)
        parent_name = unq(ext[1])
        base = self.get(lib, parent_name)
        base[1] = q(name)
        for e in base:
            if isinstance(e, list) and e and e[0] == "symbol":
                sub = unq(e[1])
                if sub.startswith(parent_name + "_"):
                    e[1] = q(name + sub[len(parent_name):])
        for p in findall(sym, "property"):
            old = prop(base, unq(p[1]))
            if old is not None:
                base[base.index(old)] = copy.deepcopy(p)
            else:
                base.append(copy.deepcopy(p))
        return base


def pins_of(sym):
    """List pins: dict(number, name, type, x, y, angle, length, unit, hidden)."""
    name = unq(sym[1]).split(":")[-1]
    out = []
    for sub in findall(sym, "symbol"):
        sname = unq(sub[1])
        m = re.match(re.escape(name) + r"_(\d+)_(\d+)$", sname)
        if not m:
            continue
        unit, style = int(m.group(1)), int(m.group(2))
        if style > 1:
            continue
        for p in findall(sub, "pin"):
            at = find(p, "at")
            ln = find(p, "length")
            hidden = any(e == "hide" for e in p) or (find(p, "hide") is not None and find(p, "hide")[1:] == ["yes"])
            out.append(dict(
                type=p[1], number=unq(find(p, "number")[1]), name=unq(find(p, "name")[1]),
                x=float(at[1]), y=float(at[2]), angle=float(at[3]) if len(at) > 3 else 0.0,
                length=float(ln[1]) if ln else 0.0, unit=unit, hidden=hidden))
    return out


def body_bbox(sym):
    """Approximate graphics bounding box in symbol coordinates (y up)."""
    xs, ys = [], []
    name = unq(sym[1]).split(":")[-1]
    for sub in findall(sym, "symbol"):
        for g in sub:
            if not isinstance(g, list):
                continue
            if g[0] == "rectangle":
                for k in ("start", "end"):
                    pt = find(g, k)
                    xs.append(float(pt[1])); ys.append(float(pt[2]))
            elif g[0] in ("polyline", "bezier"):
                pts = find(g, "pts")
                for xy in findall(pts, "xy"):
                    xs.append(float(xy[1])); ys.append(float(xy[2]))
            elif g[0] == "circle":
                c = find(g, "center"); r = float(find(g, "radius")[1])
                xs += [float(c[1]) - r, float(c[1]) + r]; ys += [float(c[2]) - r, float(c[2]) + r]
            elif g[0] == "arc":
                for k in ("start", "mid", "end"):
                    pt = find(g, k)
                    if pt:
                        xs.append(float(pt[1])); ys.append(float(pt[2]))
            elif g[0] == "pin":
                at = find(g, "at")
                xs.append(float(at[1])); ys.append(float(at[2]))
    if not xs:
        return (-1.27, -1.27, 1.27, 1.27)
    return (min(xs), min(ys), max(xs), max(ys))
