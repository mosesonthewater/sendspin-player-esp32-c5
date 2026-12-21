"""Fertigungsdaten erzeugen: Gerber + Bohrdaten (ZIP), BOM, CPL (Bestückungsdatei).

Aufruf:  python export_production.py
Ergebnis in hardware/production/.
"""
import csv
import os
import shutil
import subprocess
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(HW, "production")
PCB = os.path.join(HW, "Sendspin-Player.kicad_pcb")
SCH = os.path.join(HW, "Sendspin-Player.kicad_sch")
CLI = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "KiCad", "10.0", "bin", "kicad-cli.exe")
LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"

# Drehkorrektur für die CPL, je Teilenummer (Grad, gegen den Uhrzeigersinn), abgestimmt auf die Bestückvorschau.
# Nicht aufgeführte Teile passen ohne Korrektur (Passive, D1, J1, J3, SW1/2, U6, X1, Y1, L2, F1).
ROT_FIX = {
    "C7519": -90,      # U1 USBLC6-2SC6, SOT-23-6 (anderes Modell als U2!)
    "C131941": 180,    # U2 TPS22918, SOT-23-6
    "C141836": 180,    # U3 TLV62569, SOT-23-5
    "C2862740": 180,   # U4 TPS7A2033, SOT-23-5
    "C347373": 180,    # U5 XC6206, SOT-23-3
    "C434067": 180,    # U10 74LVC1G04, SOT-23-5
    "C7484": 180,      # U12 74AHCT1G125, SOT-23-5
    "C32843": -90,     # U7 W5500, LQFP-48
    "C2651244": -90,   # U8 SRC4382, TQFP-48
    "C107671": -90,    # U9 PCM5102A, TSSOP-20
}


def ascii_text(s):
    """Werte in reinem ASCII schreiben (verhindert Kodierungsfehler bei Fertigungs-Importen)."""
    return s.replace("Ω", "R").replace("µ", "u").replace("μ", "u").replace("°", "deg")


def ref_key(ref):
    head = ref.rstrip("0123456789")
    return head, int(ref[len(head):] or 0)


def run(*args):
    r = subprocess.run([CLI, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"kicad-cli {' '.join(args[:3])} fehlgeschlagen:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def main():
    os.makedirs(OUT, exist_ok=True)
    gdir = os.path.join(OUT, "gerber")
    shutil.rmtree(gdir, ignore_errors=True)
    os.makedirs(gdir)
    run("pcb", "export", "gerbers", "--layers", LAYERS, "--subtract-soldermask",
        "--no-x2", "--no-netlist", "-o", gdir + os.sep, PCB)
    run("pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute", "--excellon-units", "mm",
        "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", "-o", gdir + os.sep, PCB)
    zpath = os.path.join(OUT, "gerber.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)):
            z.write(os.path.join(gdir, f), f)
    # BOM aus dem Schaltplan. Teile mit Feld »Montage« = »selbst löten« werden getrennt
    # in tht_manual.csv geschrieben.
    raw_bom = os.path.join(OUT, "bom_raw.csv")
    run("sch", "export", "bom", "--fields", "Value,Reference,Footprint,LCSC,MPN,${QUANTITY},Montage,Beschaffung,Hinweis",
        "--labels", "Comment,Designator,Footprint,LCSC Part #,MPN,Qty,Montage,Beschaffung,Hinweis",
        "--group-by", "Value,Footprint,LCSC",
        "--exclude-dnp", "--ref-range-delimiter", "", "-o", raw_bom, SCH)
    bom = list(csv.DictReader(open(raw_bom, encoding="utf-8")))
    os.remove(raw_bom)
    hand = [r for r in bom if r["Montage"].strip() == "selbst löten"]
    hand_refs = {ref.strip() for r in hand for ref in r["Designator"].split(",")}
    # Zeilen mit derselben Teilenummer zusammenfassen (z. B. SW1 »Reset« und SW2 »Boot«).
    merged = {}
    for r in bom:
        if r in hand:
            continue
        key = r["LCSC Part #"].strip() or (r["Comment"], r["Footprint"])
        m = merged.setdefault(key, {"Comment": [], "Designator": [], "Footprint": r["Footprint"],
                                    "LCSC Part #": r["LCSC Part #"], "MPN": r["MPN"], "Qty": 0})
        if r["Comment"] not in m["Comment"]:
            m["Comment"].append(r["Comment"])
        m["Designator"] += [d.strip() for d in r["Designator"].split(",")]
        m["Qty"] += int(r["Qty"])
    ref_lcsc = {}
    with open(os.path.join(OUT, "bom.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_ALL)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "MPN", "Qty"])
        for m in merged.values():
            refs = sorted(m["Designator"], key=ref_key)
            for d in refs:
                ref_lcsc[d] = m["LCSC Part #"].strip()
            w.writerow([ascii_text("/".join(m["Comment"])), ",".join(refs), m["Footprint"], m["LCSC Part #"],
                        ascii_text(m["MPN"]), m["Qty"]])
    unused = set(ROT_FIX) - set(ref_lcsc.values())
    if unused:
        print("Warnung: Drehkorrektur für Teile, die nicht in der BOM stehen:", ", ".join(sorted(unused)))
    with open(os.path.join(OUT, "tht_manual.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Bezeichner", "Bauteil", "MPN", "LCSC", "Menge je Platine", "Hinweis"])
        for r in hand:
            note = "; ".join(x for x in (r["Beschaffung"].strip(), r["Hinweis"].strip()) if x)
            w.writerow([r["Designator"], r["Comment"], r["MPN"], r["LCSC Part #"], r["Qty"], note])
    # CPL: Bestückungsdatei der Oberseite
    raw = os.path.join(OUT, "pos_raw.csv")
    run("pcb", "export", "pos", "--side", "front", "--format", "csv", "--units", "mm", "--exclude-dnp",
        "-o", raw, PCB)
    rows = list(csv.DictReader(open(raw, encoding="utf-8")))
    fixed = []
    with open(os.path.join(OUT, "cpl.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
        for r in rows:
            if r["Ref"].startswith(("TP", "H")) or r["Ref"] in hand_refs:
                continue
            fix = ROT_FIX.get(ref_lcsc.get(r["Ref"], ""), 0)
            rot = (float(r["Rot"]) + fix) % 360
            if fix:
                fixed.append(f"{r['Ref']} {float(r['Rot']):g}->{rot:g}")
            w.writerow([r["Ref"], ascii_text(r["Val"]), r["Package"], r["PosX"] + "mm", r["PosY"] + "mm",
                        f"{rot:g}", "Top" if r["Side"].lower().startswith("top") else "Bottom"])
    os.remove(raw)
    print("Fertig:", zpath)
    print("Selbst löten (nicht in BOM/CPL):", ", ".join(sorted(hand_refs, key=ref_key)))
    print("Drehkorrektur:", ", ".join(fixed))


if __name__ == "__main__":
    main()
