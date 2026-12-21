"""Einfache, maßgerechte 3D-Ersatzmodelle (VRML) für die Projekt-Footprints.

Aufruf:  python models3d.py   -> ../Sendspin.3dshapes/*.wrl
Koordinaten wie im Footprint (Ursprung Pin 1, Steckseite bei -y). VRML-Einheit in KiCad = 0,1 Zoll.
Die Körper dienen der Ansicht und der Gehäusekonstruktion (Hüllmaße), nicht der Detaildarstellung.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "Sendspin.3dshapes"))
U = 2.54   # mm pro VRML-Einheit


def box(x0, y0, z0, x1, y1, z1, rgb, shin=0.3):
    """Quader in Footprint-Koordinaten (y nach unten) -> VRML (y nach oben)."""
    cx, cy, cz = (x0 + x1) / 2 / U, -(y0 + y1) / 2 / U, (z0 + z1) / 2 / U
    sx, sy, sz = abs(x1 - x0) / U, abs(y1 - y0) / U, abs(z1 - z0) / U
    r, g, b = rgb
    return (f"Transform {{ translation {cx:.4f} {cy:.4f} {cz:.4f} children [ Shape {{ "
            f"appearance Appearance {{ material Material {{ diffuseColor {r} {g} {b} shininess {shin} }} }} "
            f"geometry Box {{ size {sx:.4f} {sy:.4f} {sz:.4f} }} }} ] }}\n")


def write(name, parts):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".wrl"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("#VRML V2.0 utf8\n")
        for p in parts:
            fh.write(p)
    return name


METAL = (0.52, 0.53, 0.56)
BLACK = (0.08, 0.08, 0.09)
DARK = (0.02, 0.02, 0.02)
GOLD = (0.85, 0.65, 0.20)


def rj45():
    # Gehäuse 16,0 x 21,6 x 13,95 mm; Mitte x = -5,715; Vorderkante y = -19,81
    cx, front, back = -5.715, -19.81, 1.79
    return write("HanRun_HY931147C", [
        box(cx - 8.0, front, 0.0, cx + 8.0, back, 13.95, METAL, 0.6),
        box(cx - 5.85, front - 0.01, 2.0, cx + 5.85, front + 6.0, 10.0, DARK),            # Steckeröffnung
        box(cx - 7.4, front - 0.02, 10.6, cx - 4.4, front + 0.3, 12.4, (0.95, 0.85, 0.1)),  # LED gelb
        box(cx + 4.4, front - 0.02, 10.6, cx + 7.4, front + 0.3, 12.4, (0.1, 0.8, 0.2)),    # LED grün
    ])


def totx1350():
    # Gehäuse 13 x 13,5 x 8,5 mm, 0,3 mm Abstand zur Platine; Mitte x = 2,54; Steckseite y = -10,8
    cx, front, back = 2.54, -10.8, 2.7
    return write("Toshiba_TOTX1350", [
        box(cx - 6.5, front, 0.3, cx + 6.5, back, 8.8, BLACK),
        box(cx - 3.0, front - 0.01, 2.0, cx + 3.0, front + 4.0, 8.0, (0.25, 0.25, 0.27)),   # Buchse
        box(cx - 1.0, front + 3.9, 4.0, cx + 1.0, front + 4.1, 6.0, (0.8, 0.1, 0.1)),       # LED
    ])


def dp9700():
    # Modul 56 lang, 14 hoch; Dicke laut Datenblatt bis 19 mm (Pins 8,5 mm von einer Seite)
    return write("SDAPO_DP9700_SIP10", [
        box(-1.8, -8.5, 0.0, 54.2, 1.5, 14.0, (0.10, 0.10, 0.12)),
        box(-1.8, 1.5, 0.0, 54.2, 2.0, 14.0, (0.15, 0.45, 0.20)),                             # Modulplatine
        box(10.0, -8.52, 4.0, 40.0, -8.5, 10.0, (0.92, 0.92, 0.92)),                          # Etikett
    ])


# Ersatz für Standardteile, deren Modelle in der KiCad-Installation fehlen (Koordinaten wie im Footprint)
def hr911105a():
    # Gehäuse 16,0 x 21,3 x 13,5 mm; Footprint-Ursprung Pin 1, Steckseite bei +y (17,26)
    cx, back, front = 4.44, -4.04, 17.26
    return write("RJ45_Hanrun_HR911105A_Horizontal", [
        box(cx - 8.0, back, 0.0, cx + 8.0, front, 13.5, METAL, 0.6),
        box(cx - 5.85, front - 6.0, 2.0, cx + 5.85, front + 0.01, 10.0, DARK),             # Steckeröffnung
        box(cx - 7.4, front - 0.3, 10.6, cx - 4.4, front + 0.02, 12.4, (0.1, 0.8, 0.2)),   # LED grün (Pins 9/10)
        box(cx + 4.4, front - 0.3, 10.6, cx + 7.4, front + 0.02, 12.4, (0.95, 0.85, 0.1)), # LED gelb (Pins 11/12)
    ])


def esp32_wroom_1u():
    return write("ESP32-S3-WROOM-1U", [
        box(-9.0, -9.6, 0.0, 9.0, 9.6, 0.8, (0.10, 0.12, 0.30)),          # Modulplatine
        box(-8.2, -5.0, 0.8, 8.2, 9.0, 3.1, METAL, 0.7),                    # Abschirmblech
        box(4.7, -8.44, 0.8, 7.3, -5.84, 2.05, GOLD, 0.8),                  # U.FL
    ])


def usb_c_hro():
    return write("USB_C_Receptacle_HRO_TYPE-C-31-M-12", [
        box(-4.47, -3.65, 0.0, 4.47, 3.65, 3.26, METAL, 0.7),
        box(-4.1, 3.0, 0.45, 4.1, 3.66, 2.85, DARK),                        # Öffnung (+y)
    ])


def jack_pj320d():
    return write("Jack_3.5mm_PJ320D_Horizontal", [
        box(-6.225, -2.9, 0.0, 5.575, 2.9, 5.0, BLACK),
        box(-8.225, -2.3, 0.3, -6.225, 2.3, 4.7, BLACK),                    # Hals
        box(-8.24, -1.75, 0.75, -8.0, 1.75, 4.25, DARK),                    # Steckeröffnung
    ])


def button_ts1187a():
    return write("SW_Push_1P1T_XKB_TS-1187A", [
        box(-2.55, -2.55, 0.0, 2.55, 2.55, 1.5, (0.30, 0.30, 0.32), 0.6),
        box(-1.2, -1.2, 1.5, 1.2, 1.2, 2.4, BLACK),
    ])


def sk6812mini():
    return write("LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", [
        box(-1.75, -1.75, 0.0, 1.75, 1.75, 0.9, (0.95, 0.95, 0.95)),
        box(-1.3, -1.3, 0.9, 1.3, 1.3, 0.92, (0.95, 0.95, 0.75)),
    ])


def vqfn_hr12():
    return write("Texas_VQFN-HR-12_2x2.5mm_P0.5mm", [
        box(-1.0, -1.25, 0.0, 1.0, 1.25, 1.0, BLACK),
    ])


SUBSTITUTES = {
    "Connector_RJ:RJ45_Hanrun_HR911105A_Horizontal": "RJ45_Hanrun_HR911105A_Horizontal",
    "RF_Module:ESP32-S3-WROOM-1U": "ESP32-S3-WROOM-1U",
    "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12": "USB_C_Receptacle_HRO_TYPE-C-31-M-12",
    "Connector_Audio:Jack_3.5mm_PJ320D_Horizontal": "Jack_3.5mm_PJ320D_Horizontal",
    "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A": "SW_Push_1P1T_XKB_TS-1187A",
    "LED_SMD:LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm": "LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm",
    "Package_DFN_QFN:Texas_VQFN-HR-12_2x2.5mm_P0.5mm": "Texas_VQFN-HR-12_2x2.5mm_P0.5mm",
}

if __name__ == "__main__":
    # rj45() (HY931147C) und dp9700() entfallen seit dem Verzicht auf PoE
    print("OK:", totx1350(), hr911105a(), esp32_wroom_1u(), usb_c_hro(), jack_pj320d(),
          button_ts1187a(), sk6812mini())
