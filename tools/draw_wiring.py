import io

W, H = 2000, 1120
BG = "#fdf8ef"; DARK = "#1b1b1b"; SILVER = "#c9cdd2"; PCBBLUE = "#1c62c9"; TERM = "#1f8a4c"
GOLD = "#e8a33d"; RED = "#e02424"; BROWN = "#6b4a2f"; GREY = "#9aa0a6"; YEL = "#f0b429"
TEAL = "#0f9b8e"; PINK = "#ef6ea8"; GREEN = "#22a35a"; PURPLE = "#7c3aed"

o = []
A = o.append
FONT = "ui-sans-serif, system-ui, Segoe UI, Roboto, Helvetica, Arial, sans-serif"
A('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="%s">' % (W, H, W, H, FONT))
A('<rect width="%d" height="%d" fill="%s"/>' % (W, H, BG))
A("<style>"
  ".ttl{font-size:21px;font-weight:700;fill:#1b1b1b}"
  ".sub{font-size:13.5px;fill:#6b6b6b}"
  ".wl{font-size:14px;font-weight:600}"
  ".pw{font-size:12.5px;font-weight:700;fill:#fff}"
  ".pb{font-size:13px;font-weight:700;fill:#1b1b1b}"
  ".nt{font-size:13.5px;fill:#4b4b4b}"
  ".nb{font-size:14px;font-weight:700}"
  ".w{fill:none;stroke-width:5;stroke-linecap:round;stroke-linejoin:round}"
  ".bus{fill:none;stroke-width:6;stroke-linecap:round}"
  "</style>")


def pad(x, y, w=26, h=15):
    A('<rect x="%s" y="%s" width="%s" height="%s" rx="4" fill="%s" stroke="#a5701f" stroke-width="1"/>'
      % (x - w / 2, y - h / 2, w, h, GOLD))


def dot(x, y, c):
    A('<circle cx="%s" cy="%s" r="7" fill="%s"/>' % (x, y, c))


def wire(d, c, dash=False):
    extra = ' stroke-dasharray="14 9"' if dash else ""
    A('<path class="w" d="%s" stroke="%s"%s/>' % (d, c, extra))


def txt(x, y, s, cls="nt", anchor=None, fill=None, style=None):
    a = ' text-anchor="%s"' % anchor if anchor else ""
    f = ' fill="%s"' % fill if fill else ""
    st = ' style="%s"' % style if style else ""
    A('<text x="%s" y="%s" class="%s"%s%s%s>%s</text>' % (x, y, cls, a, f, st, s))


# ---------------- antenna chain ----------------
txt(60, 62, "Roof antenna", "ttl")
txt(60, 82, "magnetic mount &#183; 3 m &#183; SMA male, never RP-SMA", "sub")
A('<rect x="60" y="100" width="180" height="86" rx="10" fill="%s"/>' % DARK)
A('<rect x="80" y="120" width="90" height="46" rx="6" fill="%s"/>' % SILVER)
txt(190, 150, "SMA", "pw")

A('<rect x="330" y="60" width="18" height="230" rx="3" fill="#d9d2c4" stroke="#b3aa98" stroke-width="2"/>')
txt(366, 108, "SMA bulkhead in the printed wall", "nb", fill="#8a5a00")
txt(366, 130, "6.35 mm hole &#183; 3 mm wall &#183; top face, away from any switcher", "nt")
A('<circle cx="339" cy="160" r="15" fill="%s" stroke="#a5701f" stroke-width="2"/>' % GOLD)
wire("M240 143 H339 V160", PURPLE)
wire("M339 160 V240 H601 V300", PURPLE)
txt(470, 232, "u.FL pigtail, 10&#8211;15 cm", "wl", fill=PURPLE)

# ---------------- GPS ----------------
txt(430, 286, "GOOUUU MAX-M10S", "ttl")
A('<rect x="430" y="300" width="220" height="270" rx="12" fill="%s"/>' % DARK)
A('<rect x="586" y="304" width="30" height="24" rx="4" fill="%s"/>' % SILVER)
txt(601, 348, "u.FL", "pw", anchor="middle")
A('<rect x="452" y="366" width="140" height="150" rx="6" fill="#e9e9e6" stroke="#b9b9b4" stroke-width="2"/>')
txt(522, 424, "u-blox", "pb", anchor="middle")
txt(522, 448, "MAX-M10S", "pb", anchor="middle")
txt(522, 470, "00B-01", "sub", anchor="middle")
A('<circle cx="470" cy="542" r="16" fill="#b9a06a" stroke="#8a7440" stroke-width="2"/>')
txt(496, 547, "backup cell", "sub", fill="#c9c9c4")
for y, lbl in ((340, "VCC"), (380, "GND"), (420, "TX"), (460, "RX"), (500, "PPS")):
    pad(650, y)
    txt(632, y + 5, lbl, "pw", anchor="end")
txt(430, 604, "PPS on a pin &#8212; the reason to buy this one", "nb", fill=TEAL)
txt(430, 626, "TX and RX are the module&#8217;s names: its RX takes the ESP32&#8217;s TX", "nt")
txt(430, 648, "VCC is 3.3 V. The chip is a 1.76&#8211;3.6 V part, so never feed it 5 V", "nt")

# ---------------- Atom ----------------
txt(830, 266, "M5Stack AtomS3R Ext", "ttl")
A('<rect x="830" y="280" width="350" height="360" rx="18" fill="%s"/>' % DARK)
A('<rect x="960" y="270" width="90" height="18" rx="5" fill="%s"/>' % SILVER)
txt(1005, 260, "USB-C", "sub", anchor="middle")
A('<rect x="880" y="330" width="250" height="118" rx="10" fill="#2a2a2a" stroke="#454545" stroke-width="2"/>')
txt(1005, 372, "ESP32-S3-PICO-1-N8R8", "pw", anchor="middle")
txt(1005, 400, "BMI270 + BMM150 inside,", "sub", anchor="middle", fill="#9a9a9a")
txt(1005, 420, "on G0 / G45 &#8212; nothing to wire", "sub", anchor="middle", fill="#9a9a9a")
txt(1005, 508, "bottom header, drawn split.", "sub", anchor="middle", fill="#9a9a9a")
txt(1005, 528, "It is one strip underneath", "sub", anchor="middle", fill="#9a9a9a")
txt(1005, 610, "G39, the Grove port and the proto area stay free", "sub", anchor="middle", fill="#7a7a7a")
for y, lbl in ((400, "G8"), (450, "G38"), (500, "G7")):
    pad(830, y)
    txt(848, y + 5, lbl, "pw")
for y, lbl in ((340, "3V3"), (390, "GND"), (440, "G5"), (490, "G6")):
    pad(1180, y)
    txt(1162, y + 5, lbl, "pw", anchor="end")
txt(830, 678, "Grove port stays unplugged", "nb", fill=RED)
txt(830, 700, "It carries 5 V, and G1 / G2 are the only pins on it. Everything here lands on the bottom header instead.", "nt")

# ---------------- 3V3 rail ----------------
wire("M650 340 H690 V230 H1240 V340 H1180", RED)
wire("M1180 340 H1420", RED)
dot(1240, 340, RED)
txt(700, 220, "3.3 V rail &#8212; one 3V3 socket, two loads. Bus them on the proto board", "wl", fill=RED)

# ---------------- GPS signals ----------------
wire("M650 420 H742 V400 H830", GREY)
txt(672, 392, "module TX &#8594; G8", "wl", fill="#6b7076")
wire("M650 460 H762 V450 H830", YEL)
txt(672, 502, "G38 &#8594; module RX", "wl", fill="#a5751a")
wire("M650 500 H830", TEAL)
txt(676, 526, "PPS &#8594; G7", "wl", fill=TEAL)

# ---------------- CAN signals ----------------
wire("M1180 440 H1300 V430 H1420", GREY)
txt(1200, 424, "G5 &#183; TWAI RX &#8594; RX", "wl", fill="#6b7076")
wire("M1180 490 H1330 V470 H1420", PINK)
txt(1200, 518, "G6 &#183; TWAI TX &#8594; TX", "wl", fill="#c94f86")

# ---------------- transceiver ----------------
txt(1420, 286, "SN65HVD230 &#8220;VP230&#8221;", "ttl")
A('<rect x="1420" y="300" width="250" height="270" rx="12" fill="%s"/>' % PCBBLUE)
A('<rect x="1478" y="374" width="130" height="86" rx="6" fill="#111"/>')
txt(1543, 424, "65HVD230", "pw", anchor="middle")
for y, lbl in ((340, "3.3V"), (390, "GND"), (430, "RX"), (470, "TX")):
    pad(1420, y)
    txt(1438, y + 5, lbl, "pw")
A('<rect x="1500" y="486" width="130" height="58" rx="6" fill="%s"/>' % TERM)
A('<circle cx="1532" cy="515" r="12" fill="%s"/>' % GOLD)
A('<circle cx="1598" cy="515" r="12" fill="%s"/>' % GOLD)
txt(1532, 566, "CAN H", "pw", anchor="middle")
txt(1598, 566, "CAN L", "pw", anchor="middle")
txt(1420, 614, "Take its on-board 120 &#937; terminator OFF", "nb", fill="#a33d00")
txt(1420, 636, "This node taps mid-bus, and the car terminates both ends already.", "nt")
txt(1420, 658, "Mark that board, keep it for car work. RX / TX go straight across, not crossed.", "nt")
txt(1420, 680, "Meter Rs to ground first: 0 &#937; is high speed, a 10 k slope resistor is not.", "nt")

# ---------------- ground bus ----------------
A('<path class="bus" d="M600 800 H1560" stroke="%s"/>' % BROWN)
wire("M650 380 H610 V800", BROWN)
dot(610, 800, BROWN)
wire("M1180 390 H1256 V800", BROWN)
dot(1256, 800, BROWN)
wire("M1420 390 H1372 V762 H1500 V800", BROWN)
dot(1500, 800, BROWN)
txt(700, 828, "ground bus &#8212; every ground here is one node", "nb", fill=BROWN)

# ---------------- bench bus ----------------
wire("M1532 544 V930", GREEN)
wire("M1598 544 V884 H1640 V980", GREEN)
A('<path class="bus" d="M300 930 H1740" stroke="%s"/>' % GREEN)
A('<path class="bus" d="M300 980 H1740" stroke="%s" stroke-dasharray="16 10"/>' % GREEN)
dot(1532, 930, GREEN)
dot(1640, 980, GREEN)
txt(1120, 920, "CAN H", "wl", fill="#1a7d45")
txt(1120, 1006, "CAN L", "wl", fill="#1a7d45")
txt(1290, 876, "silent tap &#183; no terminator", "nb", fill=PCBBLUE)

A('<rect x="60" y="874" width="240" height="140" rx="12" fill="#ffffff" stroke="%s" stroke-width="3"/>' % DARK)
txt(180, 912, "spare ESP32 + VP230", "pb", anchor="middle")
txt(180, 938, "talker 1 &#183; terminated", "nt", anchor="middle")
txt(180, 962, "stock board, 120 &#937; left on", "nt", anchor="middle")
txt(180, 992, "120 &#937;", "nb", anchor="middle", fill="#a33d00")

A('<rect x="1740" y="874" width="220" height="140" rx="12" fill="#ffffff" stroke="%s" stroke-width="3"/>' % DARK)
txt(1850, 912, "USB-CAN adapter", "pb", anchor="middle")
txt(1850, 938, "talker 2 &#183; terminated", "nt", anchor="middle")
txt(1850, 962, "load + reference decode", "nt", anchor="middle")
txt(1850, 992, "120 &#937;", "nb", anchor="middle", fill="#a33d00")

txt(300, 1062, "Two talkers, because a listen-only node never acknowledges anything.", "nb", fill=PCBBLUE)
txt(300, 1086, "One transmitter alone with a silent partner gets no ACK, retries, goes error-passive and stops &#8212; which reads as a receive failure and is not one.", "nt")

A("</svg>")
io.open("docs/wiring-full.svg", "w", encoding="utf-8", newline="\n").write("\n".join(o) + "\n")
import xml.dom.minidom as m
m.parse("docs/wiring-full.svg")
print("ok")
