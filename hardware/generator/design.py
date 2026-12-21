"""Sendspin-Audioplayer (ESP32-C5) – Schaltplan als Netzliste.

Aufruf:  python design.py
Erzeugt das KiCad-Projekt in ../ (hardware/). Die erzeugten Dateien sind der Ausgangspunkt;
sobald im Schaltplaneditor von Hand weitergearbeitet wird, ist dieser Generator überholt.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from kicad_writer import Design, Part, Writer, effects, f   # noqa: E402
from sexpr import q                                          # noqa: E402

SYMDIR = os.environ.get("KICAD_SYMBOL_DIR",
                        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "KiCad", "10.0",
                                     "share", "kicad", "symbols"))
OUT = os.path.abspath(os.path.join(HERE, ".."))

# ============================================================== eigene Symbole


def pin(etype, x, y, ang, num, name, hidden=False):
    n = ["pin", etype, "line", ["at", f(x), f(y), str(ang)], ["length", "2.54"]]
    if hidden:
        n.append(["hide", "yes"])
    n += [["name", q(name), effects()], ["number", q(num), effects()]]
    return n


def box_symbol(name, left, right, bottom=(), ref="U", value=None, footprint="", datasheet="", desc="", keywords=""):
    """left/right: (num, name, type) | None (Lücke) | (num, name, type, 'stack') = verdeckt auf vorigem Pin."""
    def vis(lst):
        return [e for e in lst if e is None or len(e) == 3]
    n = max(len(vis(left)), len(vis(right)), 1)
    maxl = max([len(e[1]) for e in left if e] + [0])
    maxr = max([len(e[1]) for e in right if e] + [0])
    w = max(12.7, (maxl + maxr) * 1.27 + 5.08)
    w = round(w / 5.08 + 0.499) * 5.08
    ytop = 2.54 * ((n - 1) // 2)
    body_top = ytop + 2.54
    body_bot = ytop - 2.54 * n
    if bottom:
        body_bot -= 0.0
    pins = []

    hidden_nc = [0]

    def side(lst, x, ang):
        y = ytop
        last = None
        for e in lst:
            if e is None:
                y -= 2.54
                continue
            if len(e) == 4 and e[2] == "no_connect":
                # verdeckte NC-Pins bekommen eine eigene Position im Gehäuse (nicht gestapelt)
                pins.append(pin(e[2], 0, ytop - 2.54 * hidden_nc[0], 0, e[0], e[1], hidden=True))
                hidden_nc[0] += 1
                continue
            if len(e) == 4:
                pins.append(pin(e[2], x, last, ang, e[0], e[1], hidden=True))
                continue
            pins.append(pin(e[2], x, y, ang, e[0], e[1]))
            last = y
            y -= 2.54
    side(left, -w / 2 - 2.54, 0)
    side(right, w / 2 + 2.54, 180)
    bx = -2.54 * (len(bottom) - 1) / 2
    for e in bottom:
        bxs = round(bx / 2.54) * 2.54
        pins.append(pin(e[2], bxs, body_bot - 2.54, 90, e[0], e[1]))
        bx += 2.54
    props = [
        ["property", q("Reference"), q(ref), ["at", "0", f(body_top + 1.27), "0"], effects()],
        ["property", q("Value"), q(value or name), ["at", "0", f(body_bot - (5.08 if bottom else 1.27)), "0"], effects()],
        ["property", q("Footprint"), q(footprint), ["at", "0", "0", "0"], ["hide", "yes"], effects()],
        ["property", q("Datasheet"), q(datasheet), ["at", "0", "0", "0"], ["hide", "yes"], effects()],
        ["property", q("Description"), q(desc), ["at", "0", "0", "0"], ["hide", "yes"], effects()],
        ["property", q("ki_keywords"), q(keywords), ["at", "0", "0", "0"], ["hide", "yes"], effects()],
    ]
    rect = ["rectangle", ["start", f(-w / 2), f(body_top)], ["end", f(w / 2), f(body_bot)],
            ["stroke", ["width", "0.254"], ["type", "default"]], ["fill", ["type", "background"]]]
    return ["symbol", q(name), ["pin_names", ["offset", "1.016"]], ["exclude_from_sim", "no"],
            ["in_bom", "yes"], ["on_board", "yes"]] + props + [
        ["symbol", q(name + "_0_1"), rect], ["symbol", q(name + "_1_1")] + pins]


CUSTOM = [
    # RJ45 = HanRun HR911105A aus der KiCad-Bibliothek
    # ESP32-C5-WROOM-1U (Dualband-WLAN). Pinbelegung lt. Datenblatt Tab. 3-2, identisch mit Espressifs KiCad-Symbol.
    box_symbol("ESP32-C5-WROOM-1U",
               left=[("2", "3V3", "power_in"), ("3", "EN", "input"), None,
                     ("6", "IO0", "bidirectional"), ("7", "IO1", "bidirectional"), ("4", "IO2", "bidirectional"),
                     ("5", "IO3", "bidirectional"), ("17", "IO4", "bidirectional"), ("16", "IO5", "bidirectional"),
                     ("8", "IO6", "bidirectional"), ("9", "IO7", "bidirectional"), ("10", "IO8", "bidirectional"),
                     ("11", "IO9", "bidirectional"), ("12", "IO10", "bidirectional"), None,
                     ("13", "IO13/USB_D-", "bidirectional"), ("14", "IO14/USB_D+", "bidirectional")],
               right=[("25", "TXD0/IO11", "bidirectional"), ("24", "RXD0/IO12", "bidirectional"), None,
                      ("21", "IO23", "bidirectional"), ("23", "IO24", "bidirectional"), ("26", "IO25", "bidirectional"),
                      ("27", "IO26", "bidirectional"), ("18", "IO27", "bidirectional"), ("15", "IO28", "bidirectional"), None,
                      ("19", "IO15/PSRAM", "no_connect"), ("31", "ANT2", "passive"),
                      ("20", "NC", "no_connect", "stack"), ("22", "NC", "no_connect", "stack")],
               bottom=[("1", "GND", "power_in"), ("28", "GND", "passive"), ("29", "EPAD", "passive"),
                       ("30", "GND", "passive"), ("32", "GND", "passive")],
               footprint="Sendspin:ESP32-C5-WROOM-1U",
               datasheet="https://documentation.espressif.com/esp32-c5-wroom-1_wroom-1u_datasheet_en.html",
               desc="ESP32-C5 Modul, Dualband-WLAN 6 (2,4/5 GHz), BLE 5, 802.15.4, RISC-V 240 MHz, U.FL-Antennenanschluss",
               keywords="esp32-c5 wifi6 dual-band module"),
    box_symbol("TOTX1350",
               left=[("3", "A", "passive"), ("2", "K", "passive"), ("1", "NC", "no_connect", "stack")],
               right=[("4", "MNT", "passive"), ("5", "MNT", "passive", "stack")],
               ref="U", footprint="Sendspin:Toshiba_TOTX1350",
               datasheet="https://toshiba.semicon-storage.com/eu/semiconductor/product/optoelectronics/detail.TOTX1350(F).html",
               desc="Toslink-Sender (LED 650 nm, ohne Treiber), JIS F05, max. 10 Mb/s",
               keywords="toslink spdif optical transmitter"),
    # DLT2180 (Toslink-Sender mit integriertem Treiber, 2,7-5,5 V, TTL-Eingang, 25 Mb/s).
    box_symbol("DLT2180",
               left=[("3", "VIN", "passive"), ("2", "VCC", "passive"), ("1", "GND", "passive")],
               right=[],
               ref="U", footprint="Sendspin:DLT2180",
               desc="Toslink-Sender DLT2180 (LED 650 nm + Treiber), 2,7-5,5 V, TTL-Eingang, 25 Mb/s, JIS F05",
               keywords="toslink spdif optical transmitter DLT2180"),
]

POWER = {"GND": "GND", "+5V": "+5V", "+3V3": "+3V3", "+3.3VA": "+3.3VA", "+1V8": "+1V8", "VBUS": "VBUS"}

D = Design("Sendspin-Player", SYMDIR, CUSTOM, POWER)
D.title = dict(title="Sendspin-Audioplayer ESP32-C5", date="2026-11-27", rev="A (Entwurf, ESP32-C5)",
               company="", comments=["Erzeugt aus hardware/generator/design.py",
                                     "Konzept: docs/Konzept.md"])

# ============================================================== Abkürzungen
R0402 = "Resistor_SMD:R_0402_1005Metric"
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
FB0603 = "Inductor_SMD:L_0603_1608Metric"
L3015 = "Inductor_SMD:L_Sunlord_SWPA3015S"

RES = {"5.1k": "C25905", "10k": "C25744", "4.7k": "C25900", "100k": "C25741", "1M": "C26083", "1k": "C11702",
       "470": "C25117", "330": "C25104", "33": "C25105", "49.9": "C25120", "10": "C25077", "12.4k": "C2929935",
       "22k": "C25768", "33k": "C25779", "150k": "C25755", "120": "C25079", "100": "C25076"}
CAP = {"100n": ("C1525", C0402, "100nF"), "1u": ("C52923", C0402, "1uF"), "2.2u": ("C12530", C0402, "2.2uF"),
       "4.7u": ("C23733", C0402, "4.7uF"), "10u": ("C15850", C0805, "10uF"), "22u": ("C45783", C0805, "22uF"),
       "47u": ("C16780", C0805, "47uF"), "18p": ("C1549", C0402, "18pF"), "22p": ("C1555", C0402, "22pF"),
       "47p": ("C1567", C0402, "47pF C0G"), "1n": ("C1523", C0402, "1nF"), "1n_c0g": ("C106246", C0603, "1nF C0G"), "4.7n": ("C1538", C0402, "4.7nF"),
       "6.8n": ("C1542", C0402, "6.8nF"), "10n": ("C15195", C0402, "10nF"), "22n": ("C1532", C0402, "22nF"),
       "1n_2kv": ("C9196", C1206, "1nF 2kV")}

CUR = {"sheet": None, "group": None}


def use(sheet, group):
    CUR["sheet"], CUR["group"] = sheet, group


def add(part):
    part.group = CUR["group"]
    return D.add(CUR["sheet"], part)


def val_ohm(v):
    return v.replace(".", ",") if v[-1] in "kM" else v.replace(".", ",") + "Ω"


def R(ref, val, a, b, dnp=False):
    if val not in RES:
        raise SystemExit(f"{ref}: kein LCSC-Eintrag für {val}")
    return add(Part(ref, "Device:R", val_ohm(val), {"1": a, "2": b}, None, R0402, RES[val], dnp=dnp))


def C(ref, val, a, b):
    lcsc, fp, disp = CAP[val]
    return add(Part(ref, "Device:C", disp, {"1": a, "2": b}, None, fp, lcsc))


def FB(ref, a, b):
    return add(Part(ref, "Device:FerriteBead_Small", "600Ω@100MHz", {"1": a, "2": b}, None, FB0603, "C1002"))


# ============================================================== Blätter
S_PWR = D.sheet("Stromversorgung", "power.kicad_sch", "Stromversorgung: USB-C, Regler", [
    ("usb", "USB-C-Eingang (5 V)", "5,1 kΩ an CC1/CC2 = 5-V-Senke: jedes USB-Netzteil liefert 5 V, auch PD-Lader und A-auf-C-Kabel.\n"
                                   "PTC 0,75 A (Kurzschluss) + TVS SMAJ5.0A (Überspannungsspitzen). Lastschalter TPS22918 mit CT = 1 nF:\n"
                                   "Anstieg ca. 2,5 ms, begrenzt den Einschaltstrom in die Kondensatoren an +5V. Vor dem Schalter max. 10 µF.", 200),
    ("buck", "3,3 V digital (TLV62569, 2 A)", "Vout = 0,6 V × (1 + 150k/33k) = 3,33 V", 120),
    ("aldo", "3,3 V analog (TPS7A2033, 7 µVrms)", "Nur für DAC und Audio-Oszillator. Ferrit trennt vom 5-V-Bus.", 90),
    ("ldo18", "1,8 V für SRC4382-Kern", "", 70),
    ("__flags__", "PWR_FLAGs (nur für ERC)", "", 0),
])
S_MCU = D.sheet("MCU", "mcu.kicad_sch", "ESP32-C5-WROOM-1U-N8R8 (Dualband-WLAN), Taster, Status-LED", [
    ("mcu", "ESP32-C5-WROOM-1U-N8R8", "Dualband-WLAN 6: 2,4 + 5 GHz (ESPHome band_mode: AUTO). IO15 belegt der PSRAM. Boot-Modus über IO28 (Taster BOOT).\n"
                                     "Strapping: IO25/26/27/28, IO2/IO3/IO7 – dort nur Signale ohne Pull-down. USB (IO13/IO14) = Flashen und Logs.\n"
                                     "U.FL -> Pigtail -> SMA an der Rückwand, Dualband-Antenne 2,4/5 GHz verwenden.", 260),
    ("io", "Reset, Boot, I2S-Serienwiderstände, I2C-Pull-ups", "", 200),
    ("led", "Status-LED (APA106-F5, 5 mm bedrahtet; D3 selbst löten)", "5 V Versorgung. 74AHCT1G125 (TTL-Eingang, 5 V) hebt die 3,3-V-Daten auf 5 V (High ab 0,7 × VDD).\n"
                                        "DOUT geht an J4: dort lassen sich weitere adressierbare LEDs anhängen.", 90),
    ("ext", "Erweiterungsleiste J4 (selbst löten)", "Alle GPIOs sind belegt. Frei bleiben I2C (Bus mit dem SRC4382 auf 0x70, 4,7 kΩ Pull-ups),\n"
                                                    "GPIO11/GPIO12 (UART0, frei, solange die Logs über USB laufen; GPIO11 gibt beim Start Bootmeldungen aus)\n"
                                                    "und der Datenausgang der Status-LED. +5V hinter PTC 0,75 A: für Erweiterungen ca. 0,3 A.", 90),
    ("tp", "Testpunkte", "", 90),
    ("__flags__", "PWR_FLAGs (nur für ERC)", "", 0),
])
S_ETH = D.sheet("Ethernet", "ethernet.kicad_sch", "Ethernet: W5500 + RJ45 (HanRun HR911105A)", [
    ("w5500", "W5500 (SPI-Ethernet)", "Beschaltung nach WIZnet-Referenz »RJ45 with transformer«. PMODE fest auf High = alle Modi, Auto-Negotiation.\n"
                                     "AVDD über eigenen Ferrit (+3V3_ETH), je 100 nF pro AVDD-Pin.", 230),
    ("phy", "Leitungsabschluss und RJ45 (HanRun HR911105A)", "TX: 2 × 49,9 Ω nach AVDD, TCT über 10 Ω. RX: 6,8 nF Koppel-C, 2 × 49,9 Ω, Mitte an RCT und 10 nF.\n"
                                                         "Bob-Smith-Abschluss (75 Ω / 1 nF) in der Buchse, Pin 8 an GND. LEDs: grün 9/10, gelb 12/11 (Anode/Kathode).", 230),
    ("__flags__", "PWR_FLAGs (nur für ERC)", "", 0),
])
S_AUD = D.sheet("Audio", "audio.kicad_sch", "Audio: 24,576-MHz-Takt, SRC4382, PCM5102A, Klinke, Toslink", [
    ("clk", "Audio-Takt 24,576 MHz", "Einziger Audiotakt der Platine: MCLK des SRC4382 und SCK des PCM5102A (512 × 48 kHz).", 110),
    ("src", "SRC4382 – Abtastratenwandler + S/PDIF-Sender", "Port A = Slave (I2S vom ESP32), Port B = Master (aus MCLK) zum DAC, DIT aus MCLK/512.\n"
                                                         "I2C-Adresse 0x70 (A0 = A1 = 0). Reset NICHT an EN des ESP: Takt läuft beim ESP-Neustart weiter.\n"
                                                         "MUTE mit Pull-up = stumm, solange der ESP bootet. Pin-kompatibel: SRC4392.", 250),
    ("dac", "DAC PCM5102A", "Slave mit SCK vom Oszillator (keine interne PLL nötig). XSMT mit Pull-down = stumm bis zur Freigabe.", 230),
    ("out", "Line-Ausgang 3,5 mm", "1 kΩ + 1 nF C0G = Tiefpass 159 kHz. R44/R45 (unbestückt) = Pegeloption: 470 Ω ≙ −10 dB.", 150),
    ("tos", "Toslink (DLT2180)", "Puffer 74LVC1G04 (invertiert; bei S/PDIF ohne Bedeutung) über 220 Ω an den TTL-Eingang des DLT2180\n"
                                "(Treiber im Modul, 25 Mb/s). Peaking-Glied R46/C61 im Signalpfad.", 150),
    ("__flags__", "PWR_FLAGs (nur für ERC)", "", 0),
])

# ------------------------------------------------------------- Stromversorgung
use(S_PWR, "usb")
add(Part("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", {
    "A1": "GND", "A4": "VBUS", "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP", "B6": "USB_DP",
    "A7": "USB_DN", "B7": "USB_DN", "A8": "NC", "B8": "NC", "SH": "USB_SHIELD"},
    None, "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "C165948", "TYPE-C-31-M-12"))
R("R1", "5.1k", "USB_CC1", "GND")
R("R2", "5.1k", "USB_CC2", "GND")
R("R3", "1M", "USB_SHIELD", "GND")
C("C1", "4.7n", "USB_SHIELD", "GND")
add(Part("U1", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", {
    "1": "USB_DP", "6": "USB_DP", "3": "USB_DN", "4": "USB_DN", "5": "VBUS", "2": "GND"},
    None, "Package_TO_SOT_SMD:SOT-23-6", "C7519", "USBLC6-2SC6"))
add(Part("F1", "Device:Polyfuse", "0,75 A hold", {"1": "VBUS", "2": "VUSB"}, None,
         "Fuse:Fuse_1206_3216Metric", "C976305", "BSMD1206-075-30V"))
add(Part("D1", "Device:D_Zener", "SMAJ5.0A", {"1": "VUSB", "2": "GND"}, None, "Diode_SMD:D_SMA", "C2925443", "SMAJ5.0A",
         fields={"Hinweis": "TVS unidirektional 5 V, Kathode an VUSB. C2925443 ist Preferred Part (bei Economic ohne Rüstgebühr)"}))
C("C2", "1u", "VUSB", "GND")
add(Part("U2", "Power_Management:TPS22917DBV", "TPS22918DBVR", {
    "1": "VUSB", "2": "GND", "3": "VUSB", "4": "USB_SS", "5": "USB_QOD", "6": "+5V"},
    None, "Package_TO_SOT_SMD:SOT-23-6", "C131941", "TPS22918DBVR",
    fields={"Hinweis": "TPS22918 ist pinkompatibel zum Symbol TPS22917 (VIN, GND, ON, CT, QOD, VOUT)"}))
C("C3", "1n", "USB_SS", "GND")
R("R4", "100", "USB_QOD", "+5V")         # Schnellentladung von +5V beim Abschalten über 100 Ω (Datenblatt: REXT)
# U2/C3 = USB-Lastschalter mit Sanftanlauf
C("C8", "22u", "+5V", "GND")
C("C9", "22u", "+5V", "GND")
C("C10", "100n", "+5V", "GND")

use(S_PWR, "buck")
add(Part("U3", "Regulator_Switching:TLV62569DBV", "TLV62569DBVR", {
    "4": "+5V", "1": "+5V", "2": "GND", "3": "BUCK_SW", "5": "BUCK_FB"},
    None, "Package_TO_SOT_SMD:SOT-23-5", "C141836", "TLV62569DBVR"))
C("C11", "10u", "+5V", "GND")
add(Part("L2", "Device:L", "2,2µH", {"1": "BUCK_SW", "2": "+3V3"}, None, L3015, "C43389", "SWPA3015S2R2MT"))
R("R12", "150k", "+3V3", "BUCK_FB")
R("R13", "33k", "BUCK_FB", "GND")
C("C12", "22p", "+3V3", "BUCK_FB")
C("C13", "22u", "+3V3", "GND")

use(S_PWR, "aldo")
FB("FB1", "+5V", "5V_ALDO")
add(Part("U4", "Regulator_Linear:TPS7A20xxxDBV", "TPS7A2033PDBVR", {
    "1": "5V_ALDO", "3": "5V_ALDO", "2": "GND", "5": "+3.3VA"},
    None, "Package_TO_SOT_SMD:SOT-23-5", "C2862740", "TPS7A2033PDBVR"))
C("C14", "1u", "5V_ALDO", "GND")
C("C15", "1u", "+3.3VA", "GND")

use(S_PWR, "ldo18")
add(Part("U5", "Regulator_Linear:XC6206PxxxMR", "XC6206P182MR", {"3": "+3V3", "2": "+1V8", "1": "GND"},
         None, "Package_TO_SOT_SMD:SOT-23-3", "C347373", "XC6206P182MR"))
C("C16", "1u", "+3V3", "GND")
C("C17", "1u", "+1V8", "GND")

# ------------------------------------------------------------- MCU
use(S_MCU, "mcu")
add(Part("U6", "Sendspin:ESP32-C5-WROOM-1U", "ESP32-C5-WROOM-1U-N8R8", {
    "1": "GND", "2": "+3V3", "3": "ESP_EN",
    "4": "ETH_MISO", "5": "LED_DIN", "6": "ETH_INT", "7": "ETH_RST", "8": "ETH_SCLK", "9": "ETH_MOSI",
    "10": "SRC_RDY", "11": "DAC_XSMT", "12": "ETH_CS", "13": "USB_DN", "14": "USB_DP",
    "15": "ESP_BOOT", "16": "I2C_SDA", "17": "I2C_SCL", "18": "SRC_MUTE", "19": "NC", "20": "NC",
    "21": "I2S_BCK_E", "22": "NC", "23": "I2S_LRCK_E", "24": "UART_RX", "25": "UART_TX",
    "26": "I2S_DOUT_E", "27": "SRC_RST", "28": "GND", "29": "GND", "30": "GND", "31": "NC", "32": "GND"},
    None, "Sendspin:ESP32-C5-WROOM-1U", "C54951858", "ESP32-C5-WROOM-1U-N8R8",
    fields={"Alternative": "ESP32-C5-WROOM-1U-N16R8 (C54951857)"}))
C("C18", "22u", "+3V3", "GND")
C("C19", "100n", "+3V3", "GND")

use(S_MCU, "io")
R("R14", "10k", "ESP_EN", "+3V3")
C("C20", "1u", "ESP_EN", "GND")
add(Part("SW1", "Switch:SW_Push", "Reset", {"1": "ESP_EN", "2": "GND"}, None,
         "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B"))
R("R15", "10k", "ESP_BOOT", "+3V3")
add(Part("SW2", "Switch:SW_Push", "Boot", {"1": "ESP_BOOT", "2": "GND"}, None,
         "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B"))
R("R16", "33", "I2S_BCK_E", "I2S_BCK")
R("R17", "33", "I2S_LRCK_E", "I2S_LRCK")
R("R18", "33", "I2S_DOUT_E", "I2S_DOUT")
R("R19", "4.7k", "I2C_SDA", "+3V3")
R("R20", "4.7k", "I2C_SCL", "+3V3")

use(S_MCU, "led")
add(Part("U12", "74xGxx:74AHCT1G125", "74AHCT1G125", {"1": "GND", "2": "LED_DIN", "3": "GND", "4": "LED_DRV", "5": "+5V"},
         None, "Package_TO_SOT_SMD:SOT-23-5", "C7484", "SN74AHCT1G125DBVR",
         fields={"Hinweis": "Pegelwandler 3,3 V -> 5 V für die LED-Daten (OE = GND, immer aktiv)"}))
C("C64", "100n", "+5V", "GND")
R("R35", "33", "LED_DRV", "LED_DIN_5V")
# Bedrahtete 5-mm-LED mit Controller (APA106-F5). KiCad-Symbol NeoPixel_THT zählt
# von der abgeflachten Seite: 1 DOUT, 2 GND (längstes Bein), 3 VDD, 4 DIN (Datenblatt APA106 zählt umgekehrt).
add(Part("D3", "LED:NeoPixel_THT", "APA106-F5", {"1": "LED_DOUT", "2": "GND", "3": "+5V", "4": "LED_DIN_5V"},
         None, "LED_THT:LED_D5.0mm-4_RGB_Staggered_Pins", None, "APA106-F5",
         fields={"Montage": "selbst löten",
                 "Beschaffung": "APA106-F5 / PL9823-F5 (5 mm bedrahtet)",
                 "Hinweis": "Abgeflachte Seite = Pad 1 (DOUT, eckiges Pad); längstes Bein = GND. Beine abwechselnd "
                            "leicht spreizen (versetzte Löcher). ESPHome: chipset APA106"}))
C("C21", "100n", "+5V", "GND")

use(S_MCU, "ext")
add(Part("J4", "Connector_Generic:Conn_01x09", "Erweiterung", {
    "1": "+5V", "2": "LED_DOUT", "3": "GND", "4": "UART_TX", "5": "UART_RX", "6": "GND", "7": "+3V3",
    "8": "I2C_SCL", "9": "I2C_SDA"},
    None, "Connector_PinHeader_2.54mm:PinHeader_1x09_P2.54mm_Vertical", None, "Stiftleiste 1×9, 2,54 mm",
    fields={"Montage": "selbst löten",
            "Hinweis": "1 +5V, 2 LED-Daten 5 V (LED DOUT), 3 GND, 4 GPIO11/TXD0, 5 GPIO12/RXD0, 6 GND, "
                       "7 +3V3, 8 SCL (GPIO4), 9 SDA (GPIO5)"}))

use(S_MCU, "tp")
for i, (net, name) in enumerate([("+5V", "+5V"), ("+3V3", "+3V3"), ("GND", "GND"), ("UART_TX", "TXD0"), ("UART_RX", "RXD0"),
                                  ("+3.3VA", "3V3_A"), ("+1V8", "1V8"), ("AOUT_L", "OUT_L"), ("AOUT_R", "OUT_R")], 1):
    tp = add(Part(f"TP{i}", "Connector:TestPoint", name, {"1": net}, None, "TestPoint:TestPoint_Pad_D1.0mm"))
    tp.in_bom = False

# ------------------------------------------------------------- Ethernet
use(S_ETH, "w5500")
w5500 = {"1": "ETH_TXN", "2": "ETH_TXP", "3": "GND", "4": "+3V3_ETH", "5": "ETH_RXN_C", "6": "ETH_RXP_C",
         # Pin 23 (RSVD): laut Datenblatt v1.1.0 Abschnitt 1.1 »must be tied to GND« (38–42 dagegen NC).
         "10": "ETH_EXRES", "18": "NC", "20": "ETH_TOCAP", "22": "ETH_1V2", "23": "GND", "24": "NC",
         "25": "ETH_LINKLED", "26": "NC", "27": "ETH_ACTLED", "28": "+3V3", "29": "GND",
         "30": "ETH_XI", "31": "ETH_XO", "32": "ETH_CS", "33": "ETH_SCLK", "34": "ETH_MISO", "35": "ETH_MOSI",
         "36": "ETH_INT", "37": "ETH_RST", "43": "+3V3", "44": "+3V3", "45": "+3V3"}
for n in ("38", "39", "40", "41", "42"):
    w5500[n] = "NC"
add(Part("U7", "Interface_Ethernet:W5500", "W5500", w5500, None, "Package_QFP:LQFP-48_7x7mm_P0.5mm", "C32843", "W5500"))
FB("FB2", "+3V3", "+3V3_ETH")
C("C22", "10u", "+3V3_ETH", "GND")
for i in range(6):
    C(f"C{23 + i}", "100n", "+3V3_ETH", "GND")
C("C29", "10u", "+3V3", "GND")
C("C30", "100n", "+3V3", "GND")
C("C31", "10n", "ETH_1V2", "GND")
C("C32", "4.7u", "ETH_TOCAP", "GND")
R("R21", "12.4k", "ETH_EXRES", "GND")
add(Part("Y1", "Device:Crystal_GND24", "25MHz", {"1": "ETH_XI", "3": "ETH_XO", "2": "GND"}, None,
         "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "C9006", "X322525MOB4SI"))
C("C33", "18p", "ETH_XI", "GND")
C("C34", "18p", "ETH_XO", "GND")
R("R22", "1M", "ETH_XI", "ETH_XO")
R("R23", "10k", "ETH_RST", "+3V3")

use(S_ETH, "phy")
R("R24", "49.9", "ETH_TXP", "+3V3_ETH")
R("R25", "49.9", "ETH_TXN", "+3V3_ETH")
R("R26", "10", "ETH_TCT", "+3V3_ETH")
C("C35", "22n", "ETH_TCT", "GND")
C("C36", "6.8n", "ETH_RXP_C", "ETH_RXP")
C("C37", "6.8n", "ETH_RXN_C", "ETH_RXN")
R("R27", "49.9", "ETH_RXP_C", "ETH_RXCT")
R("R28", "49.9", "ETH_RXN_C", "ETH_RXCT")
C("C38", "10n", "ETH_RXCT", "GND")
R("R29", "330", "ETH_ACTLED", "ETH_LEDY_K")
R("R30", "330", "ETH_LINKLED", "ETH_LEDG_K")
add(Part("J2", "Connector:RJ45_Hanrun_HR911105A_Horizontal", "HR911105A", {
    "1": "ETH_TXP", "2": "ETH_TXN", "3": "ETH_RXP", "4": "ETH_TCT", "5": "ETH_RXCT", "6": "ETH_RXN",
    "7": "NC", "8": "GND",
    "9": "+3V3", "10": "ETH_LEDG_K", "12": "+3V3", "11": "ETH_LEDY_K", "SH": "ETH_SHIELD"},
    None, "Connector_RJ:RJ45_Hanrun_HR911105A_Horizontal", "C12074", "HR911105A",
    fields={"Montage": "selbst löten", "Hinweis": "Nur auf Platinen mit LAN nötig"}))
R("R31", "1M", "ETH_SHIELD", "GND")
C("C39", "1n_2kv", "ETH_SHIELD", "GND")

# ------------------------------------------------------------- Audio
use(S_AUD, "clk")
FB("FB3", "+3.3VA", "+3V3_OSC")
add(Part("X1", "Oscillator:ASV-xxxMHz", "24,576MHz", {"1": "+3V3_OSC", "4": "+3V3_OSC", "2": "GND", "3": "OSC_OUT"},
         None, "Oscillator:Oscillator_SMD_Abracon_ASV-4Pin_7.0x5.1mm", "C1988904", "ASV-24.576MHZ-EJ-T"))
C("C40", "100n", "+3V3_OSC", "GND")
C("C41", "1u", "+3V3_OSC", "GND")
R("R32", "33", "OSC_OUT", "SRC_MCLK")
R("R33", "33", "OSC_OUT", "DAC_SCK")

use(S_AUD, "src")
src = {str(n): "NC" for n in range(1, 9)}
src.update({"9": "+3V3", "10": "GND", "11": "NC", "12": "NC", "13": "GND", "14": "SRC_MUTE", "15": "SRC_RDY",
            "16": "GND", "17": "+1V8", "18": "+3V3", "19": "GND", "20": "I2C_SCL", "21": "GND", "22": "I2C_SDA",
            "23": "NC", "24": "SRC_RST", "25": "SRC_MCLK", "26": "NC", "27": "NC", "28": "NC", "29": "NC",
            "30": "GND", "31": "NC", "32": "NC", "33": "+3V3", "34": "SPDIF_TTL", "35": "SRC_BLS", "36": "NC",
            "37": "I2S_BCK", "38": "I2S_LRCK", "39": "I2S_DOUT", "40": "NC", "42": "+3V3", "43": "GND", "44": "GND",
            "45": "SRC_SDOUTB", "46": "GND", "47": "SRC_LRCKB", "48": "SRC_BCKB"})
add(Part("U8", "Audio:SRC4392xPFB", "SRC4382IPFBR", src, None, "Package_QFP:TQFP-48_7x7mm_P0.5mm",
         "C2651244", "SRC4382IPFBR", fields={"Alternative": "SRC4392IPFBR (C2860057), pin- und registerkompatibel"}))
C("C42", "100n", "+3V3", "GND")
C("C43", "100n", "+3V3", "GND")
C("C44", "100n", "+3V3", "GND")
C("C45", "10u", "+3V3", "GND")
C("C63", "100n", "+3V3", "GND")          # Versorgungspins 9, 33, 42 + CPM (Pin 18, kein Versorgungspin)
C("C46", "100n", "+1V8", "GND")
C("C47", "1u", "+1V8", "GND")
R("R34", "10k", "SRC_MUTE", "+3V3")
R("R36", "10k", "SRC_RST", "+3V3")
C("C48", "100n", "SRC_RST", "GND")
R("R37", "10k", "SRC_BLS", "GND")
R("R38", "33", "SRC_BCKB", "DAC_BCK")
R("R39", "33", "SRC_LRCKB", "DAC_LRCK")
R("R40", "33", "SRC_SDOUTB", "DAC_DIN")

use(S_AUD, "dac")
add(Part("U9", "Audio:PCM5102A", "PCM5102APWR", {
    "1": "+3.3VA", "2": "DAC_CAPP", "3": "GND", "4": "DAC_CAPM", "5": "DAC_VNEG", "6": "DAC_OUTL", "7": "DAC_OUTR",
    "8": "+3.3VA", "9": "GND", "10": "GND", "11": "GND", "12": "DAC_SCK", "13": "DAC_BCK", "14": "DAC_DIN",
    "15": "DAC_LRCK", "16": "GND", "17": "DAC_XSMT", "18": "DAC_LDOO", "19": "GND", "20": "+3.3VA"},
    None, "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm", "C107671", "PCM5102APWR"))
C("C49", "2.2u", "DAC_CAPP", "DAC_CAPM")
C("C50", "2.2u", "DAC_VNEG", "GND")
C("C51", "100n", "DAC_LDOO", "GND")
for i, n in enumerate(("CPVDD", "AVDD", "DVDD")):
    C(f"C{52 + 2 * i}", "100n", "+3.3VA", "GND")
    C(f"C{53 + 2 * i}", "10u", "+3.3VA", "GND")
R("R41", "10k", "DAC_XSMT", "GND")

use(S_AUD, "out")
R("R42", "1k", "DAC_OUTL", "AOUT_L")
R("R43", "1k", "DAC_OUTR", "AOUT_R")
C("C58", "1n_c0g", "AOUT_L", "GND")
C("C59", "1n_c0g", "AOUT_R", "GND")
R("R44", "470", "AOUT_L", "GND", dnp=True)
R("R45", "470", "AOUT_R", "GND", dnp=True)
add(Part("J3", "Connector_Audio:AudioJack4", "PJ-320D", {"T": "AOUT_L", "R1": "AOUT_R", "R2": "GND", "S": "GND"},
         None, "Connector_Audio:Jack_3.5mm_PJ320D_Horizontal", "C431535", "PJ-320D",
         fields={"Hinweis": "T = links, R1 = rechts; R2 liegt bei TRS-Steckern auf der Hülse"}))

use(S_AUD, "tos")
add(Part("U10", "74xGxx:74LVC1G04", "74LVC1G04", {"2": "SPDIF_TTL", "4": "TOS_DRV", "3": "GND", "5": "+3V3"},
         None, "Package_TO_SOT_SMD:SOT-23-5", "C434067", "SN74LVC1G04DBVR"))
C("C60", "100n", "+3V3", "GND")
R("R46", "120", "TOS_DRV", "TOS_MID")
C("C61", "47p", "TOS_DRV", "TOS_MID")
R("R47", "100", "TOS_MID", "TOS_K")
add(Part("U11", "Sendspin:DLT2180", "DLT2180", {"1": "GND", "2": "+3V3", "3": "TOS_K"},
         None, "Sendspin:DLT2180", None, "DLT2180 (Transmitting)",
         fields={"Montage": "selbst löten",
                 "Beschaffung": "DLT2180, Variante Transmitting (TTL-Eingang, JIS F05)",
                 "Hinweis": "Pin 1 GND (eckiges Pad, links), 2 Vcc, 3 Vin. Nasenspitze an der Platinenkante. "
                            "Rasthaken in die Ø1,8-Löcher (bei Abweichung kürzen)"}))
C("C62", "100n", "+3V3", "GND")

# ------------------------------------------------------------- Root
for i in range(1, 5):
    h = D.add(None, Part(f"H{i}", "Mechanical:MountingHole", "M3", {}, None, "MountingHole:MountingHole_3.2mm_M3"))
    h.in_bom = False

D.root_texts = [
    ("Sendspin-Audioplayer ESP32-C5 – Übersicht", 20.32, 20.32, 3.0),
    ("Blätter: Stromversorgung · MCU · Ethernet · Audio. Verbindungen zwischen den Blättern über globale Labels.\n"
     "Signalweg: ESP32-C5 --I2S 48 kHz--> SRC4382 (ASRC) --Port B--> PCM5102A --> Klinke;  SRC4382 DIT --> 74LVC1G04 --> DLT2180 (Toslink).\n"
     "Takt: 24,576-MHz-Oszillator für SRC4382 (MCLK) und PCM5102A (SCK). Der I2S-Takt des ESP erreicht keinen Ausgang.\n"
     "Strom: USB-C --> PTC + TVS --> Lastschalter TPS22918 --> +5V --> TLV62569 (+3V3), TPS7A2033 (+3.3VA), XC6206 (+1V8).", 20.32, 27.94, 1.5),
    ("Bestückungsvarianten:\n"
     "  Pegel −10 dB:  R44/R45 = 470 Ω bestücken (sonst DNP).\n"
     "  Manuell bestückt (Feld »Montage«): J2 RJ45 (nur mit LAN), U11 DLT2180 (nur mit Toslink),\n"
     "  J4 Erweiterungsleiste, D3 Status-LED (APA106-F5).\n\n"
     "Projekt-Footprint (Bibliothek »Sendspin«, erzeugt mit generator/footprints.py): DLT2180.\n"
     "  Alle anderen aus der KiCad-Standardbibliothek (RJ45: Connector_RJ:RJ45_Hanrun_HR911105A_Horizontal).\n"
     "Steckseite von Toslink liegt im Footprint oben (-y) und gehört an die Platinenkante.", 20.32, 120.0, 1.5),
]

if __name__ == "__main__":
    D.check()
    w = Writer(D, OUT)
    flags = w.write()
    n = len(D.all_parts())
    print(f"OK: {n} Bauteile, {len(w.nets)} Netze, PWR_FLAG auf: {', '.join(sorted(flags))}")
    print("Dateien in", OUT)
