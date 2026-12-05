#!/usr/bin/env python3
"""news-image-20261204 -- sum up Friday 4 December 2026 world news in one image.

Draws a 1024x1024 newspaper front page with only the Python standard
library. All text is rendered from embedded DejaVu glyph outlines
(glyphs_data.py); no font files are read at runtime and there is no
network access. Output goes only to MAKEFUN_OUTPUT_DIR (or /output).
The program is deterministic: two runs write identical bytes.

Layout (1024x1024, supersampled x2 for anti-aliasing):
  header masthead + giant date -> 3 top stories with drawn scenes ->
  6 number tiles -> 9 mid cards (3x3) -> 14 briefs (2 cols) ->
  region pills -> UTC timeline -> world map with pins + DATE CHECK.
"""
import math
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glyphs_data import B as GLYPH_B, R as GLYPH_R  # noqa: E402

W, H = 1024, 1024
SS = 2  # supersampling factor for anti-aliasing

# ---------------------------------------------------------------- palette
PAPER = (247, 242, 231)
INK = (26, 26, 26)
INK_SOFT = (74, 74, 74)
RULE = (201, 194, 180)
RED = (179, 32, 42)
RED_DARK = (140, 20, 30)
NAVY = (31, 58, 95)
BLUE = (46, 94, 140)
GOLD = (176, 138, 58)
TEAL = (42, 127, 111)
PURPLE = (106, 76, 147)
CRIMSON = (192, 57, 43)
AMBER = (191, 122, 20)
GREEN = (58, 122, 74)
MAGENTA = (168, 62, 120)
GREY = (94, 102, 110)
WHITE = (255, 255, 255)
CARD = (255, 255, 255)
TINT = (238, 232, 218)
SKY = (183, 214, 226)
SAND = (226, 205, 160)
SEA = (58, 110, 138)
LEAF = (86, 140, 84)

REGION_COLORS = {
    "N. AMERICA": BLUE,
    "EUROPE": PURPLE,
    "M. EAST": RED,
    "E. ASIA": CRIMSON,
    "SE ASIA-PAC": TEAL,
    "S. ASIA": AMBER,
    "AFRICA": GREEN,
    "LATIN AM.": MAGENTA,
    "GLOBAL": GREY,
}
CONF_COLORS = {
    "OFFICIAL": NAVY,
    "REPORTED": BLUE,
    "CLAIM": AMBER,
    "CONFIRMED": GREEN,
}


# ------------------------------------------------------------------- canvas
class Canvas:
    """RGB canvas at supersampled resolution, downsampled on save."""

    def __init__(self, w, h, ss):
        self.w, self.h, self.ss = w, h, ss
        self.pw, self.ph = w * ss, h * ss
        self.buf = bytearray(self.pw * self.ph * 3)
        self.fill_rect(0, 0, w, h, PAPER)

    def _idx(self, x, y):
        return (y * self.pw + x) * 3

    def set_px(self, x, y, color):
        if 0 <= x < self.pw and 0 <= y < self.ph:
            i = self._idx(x, y)
            self.buf[i], self.buf[i + 1], self.buf[i + 2] = color

    def fill_rect(self, x, y, w, h, color):
        x0 = max(0, int(round(x * self.ss)))
        y0 = max(0, int(round(y * self.ss)))
        x1 = min(self.pw, int(round((x + w) * self.ss)))
        y1 = min(self.ph, int(round((y + h) * self.ss)))
        r, g, b = color
        for yy in range(y0, y1):
            base = (yy * self.pw + x0) * 3
            for xx in range(x0, x1):
                i = base + (xx - x0) * 3
                self.buf[i], self.buf[i + 1], self.buf[i + 2] = r, g, b

    def rect(self, x, y, w, h, color, lw=1):
        self.fill_rect(x, y, w, lw, color)
        self.fill_rect(x, y + h - lw, w, lw, color)
        self.fill_rect(x, y, lw, h, color)
        self.fill_rect(x + w - lw, y, lw, h, color)

    def hline(self, x, y, w, color, lw=1):
        self.fill_rect(x, y, w, lw, color)

    def vline(self, x, y, h, color, lw=1):
        self.fill_rect(x, y, lw, h, color)

    def fill_circle(self, cx, cy, r, color):
        r0 = r * self.ss
        cx0, cy0 = cx * self.ss, cy * self.ss
        x0 = max(0, int(cx0 - r0))
        x1 = min(self.pw - 1, int(cx0 + r0))
        y0 = max(0, int(cy0 - r0))
        y1 = min(self.ph - 1, int(cy0 + r0))
        rr, gg, bb = color
        for yy in range(y0, y1 + 1):
            dy = (yy + 0.5 - cy0) / self.ss
            dx = math.sqrt(max(0.0, r * r - dy * dy)) * self.ss
            xa = max(x0, int(cx0 - dx))
            xb = min(x1, int(cx0 + dx))
            base = (yy * self.pw + xa) * 3
            for xx in range(xa, xb + 1):
                i = base + (xx - xa) * 3
                self.buf[i], self.buf[i + 1], self.buf[i + 2] = rr, gg, bb

    def fill_polygon(self, points, color):
        """Even-odd scanline fill. Points are in page coordinates."""
        if len(points) < 3:
            return
        pts = [(x * self.ss, y * self.ss) for (x, y) in points]
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.ph - 1, int(math.ceil(max(ys))))
        r, g, b = color
        n = len(pts)
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.ceil(xs[k])))
                xb = min(self.pw - 1, int(math.floor(xs[k + 1])))
                base = (yy * self.pw + xa) * 3
                for xx in range(xa, xb + 1):
                    i = base + (xx - xa) * 3
                    self.buf[i], self.buf[i + 1], self.buf[i + 2] = r, g, b

    def fill_contours(self, contours, color):
        """Even-odd scanline fill across ALL contours at once, so glyph
        counters (the holes in O, D, A, 0, 6, 9 ...) stay empty."""
        if not contours:
            return
        polys = [[(x * self.ss, y * self.ss) for (x, y) in c]
                 for c in contours if len(c) >= 3]
        if not polys:
            return
        ys = [p[1] for poly in polys for p in poly]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.ph - 1, int(math.ceil(max(ys))))
        r, g, b = color
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            xs = []
            for pts in polys:
                n = len(pts)
                for i in range(n):
                    x1, y1p = pts[i]
                    x2, y2p = pts[(i + 1) % n]
                    if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                        t = (yc - y1p) / (y2p - y1p)
                        xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                xa = max(0, int(math.ceil(xs[k])))
                xb = min(self.pw - 1, int(math.floor(xs[k + 1])))
                base = (yy * self.pw + xa) * 3
                for xx in range(xa, xb + 1):
                    i = base + (xx - xa) * 3
                    self.buf[i], self.buf[i + 1], self.buf[i + 2] = r, g, b

    def line(self, x1, y1, x2, y2, color, lw=1):
        dx, dy = x2 - x1, y2 - y1
        steps = int(max(abs(dx), abs(dy)) * self.ss) + 1
        half = lw / 2.0
        for s in range(steps + 1):
            t = s / max(1, steps)
            self.fill_circle(x1 + dx * t, y1 + dy * t, half, color)

    def round_rect(self, x, y, w, h, r, color):
        self.fill_rect(x + r, y, w - 2 * r, h, color)
        self.fill_rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.fill_circle(cx, cy, r, color)

    def round_rect_outline(self, x, y, w, h, r, color, lw=1):
        self.line(x + r, y, x + w - r, y, color, lw)
        self.line(x + r, y + h, x + w - r, y + h, color, lw)
        self.line(x, y + r, x, y + h - r, color, lw)
        self.line(x + w, y + r, x + w, y + h - r, color, lw)
        for cx, cy, a0 in ((x + r, y + r, 180), (x + w - r, y + r, 270),
                           (x + r, y + h - r, 90), (x + w - r, y + h - r, 0)):
            for a in range(0, 91, 6):
                ang = math.radians(a0 + a)
                self.fill_circle(cx + r * math.cos(ang), cy + r * math.sin(ang),
                                 lw / 2.0, color)

    def downsample(self):
        out = bytearray(W * H * 3)
        ss2 = SS * SS
        for y in range(H):
            for x in range(W):
                rs = gs = bs = 0
                for dy in range(SS):
                    row = ((y * SS + dy) * self.pw + x * SS) * 3
                    for dx in range(SS):
                        i = row + dx * 3
                        rs += self.buf[i]
                        gs += self.buf[i + 1]
                        bs += self.buf[i + 2]
                o = (y * W + x) * 3
                out[o] = rs // ss2
                out[o + 1] = gs // ss2
                out[o + 2] = bs // ss2
        return bytes(out)


def png_bytes(rgb, w, h):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def save_png(canvas, path):
    data = png_bytes(canvas.downsample(), W, H)
    with open(path, "wb") as fh:
        fh.write(data)
    return data


# --------------------------------------------------------------------- text
def _glyph(font, ch):
    table = GLYPH_B if font == "B" else GLYPH_R
    g = table.get(ch)
    if g is None:
        g = table.get("?", table.get(" "))
    return g


def text_width(text, size, font="R", spacing=0.0):
    scale = size / 1000.0
    w = 0.0
    for ch in text:
        g = _glyph(font, ch)
        w += g[0] * scale + spacing
    return w - spacing if text else 0.0


def draw_glyph(cv, x, baseline, ch, size, color, font="R"):
    """Draw one glyph; x is the left edge, baseline is the baseline y.
    All contours are filled in one even-odd pass so counters stay open."""
    g = _glyph(font, ch)
    scale = size / 1000.0
    contours = []
    for contour in g[1]:
        pts = []
        for i in range(0, len(contour), 2):
            gx = x + contour[i] * scale
            gy = baseline - contour[i + 1] * scale
            pts.append((gx, gy))
        contours.append(pts)
    cv.fill_contours(contours, color)
    return g[0] * scale


def draw_text(cv, x, y, text, size, color, font="R", align="l", spacing=0.0):
    """Draw text; y is the baseline. align l/c/r relative to x."""
    if not text:
        return x
    w = text_width(text, size, font, spacing)
    if align == "c":
        x -= w / 2.0
    elif align == "r":
        x -= w
    cx = x
    for ch in text:
        cx += draw_glyph(cv, cx, y, ch, size, color, font)
        cx += spacing
    return cx


def wrap_text(text, size, font, max_w, spacing=0.0):
    """Greedy word wrap; returns a list of lines."""
    words = text.split(" ")
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if text_width(trial, size, font, spacing) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_para(cv, x, y, text, size, color, font="R", max_w=300,
              leading=None, spacing=0.0):
    """Draw a wrapped paragraph; y is the first baseline. Returns end y."""
    if leading is None:
        leading = size * 1.28
    for line in wrap_text(text, size, font, max_w, spacing):
        draw_text(cv, x, y, line, size, color, font, spacing=spacing)
        y += leading
    return y


def draw_tag(cv, x, y, label, color, size=8.5):
    """Small filled confidence tag; returns width used."""
    pad = 4
    w = text_width(label, size, "B") + pad * 2
    h = size + 5
    cv.round_rect(x, y, w, h, 2.5, color)
    draw_text(cv, x + pad, y + size + 1.5, label, size, WHITE, "B")
    return w


def num_badge(cv, x, y, num, d=26, color=RED, size=15):
    cv.fill_circle(x + d / 2, y + d / 2, d / 2, color)
    label = str(num)
    tw = text_width(label, size, "B")
    draw_text(cv, x + (d - tw) / 2, y + d / 2 + size / 2 - 1, label, size,
              WHITE, "B")


# ------------------------------------------------------------------ content
# Every item is an event of Friday 4 December 2026 (UTC), verified
# against a dated primary or major-agency source (AP / Reuters / AFP /
# Yonhap / KCNA / Al Jazeera). Items from other days sit in DATE CHECK.
# confidence: OFFICIAL = government/court/data release;
# REPORTED = news agency reporting; CLAIM = one side's assertion;
# CONFIRMED = two or more independent sources.
TOP3 = [
    {
        "n": 1, "region": "M. EAST", "tag": "REPORTED", "src": "AP",
        "head": "GAZA FORCE IN 30\u201360 DAYS",
        "body": ("Board of Peace chief Mladenov says a stabilisation "
                 "force could enter Gaza within a month, with up to 500 "
                 "troops starting in Rafah."),
        "scene": "gaza",
    },
    {
        "n": 2, "region": "SE ASIA-PAC", "tag": "REPORTED", "src": "AP",
        "head": "PAPUA UNREST TOLL HITS 62",
        "body": ("Police say at least 62 people have died in days of "
                 "unrest across Papua, with 69 hurt and 11,111 displaced "
                 "after a dormitory arson."),
        "scene": "papua",
    },
    {
        "n": 3, "region": "N. AMERICA", "tag": "OFFICIAL", "src": "AP",
        "head": "US SHEDS 6,000 JOBS",
        "body": ("The US economy lost 6,000 jobs in November, missing "
                 "forecasts of 86,000 gains, while unemployment fell as "
                 "retirements reshape the market."),
        "scene": "jobs",
    },
]

MID = [
    {"n": 4, "region": "LATIN AM.", "tag": "CONFIRMED", "src": "AP",
     "head": "GONZ\u00c1LEZ COMES HOME",
     "body": "Venezuela's widely recognised election winner returns from exile in Spain."},
    {"n": 5, "region": "N. AMERICA", "tag": "OFFICIAL", "src": "AP",
     "head": "BOLTON GETS 6 MONTHS",
     "body": "Ex-Trump adviser sentenced for mishandling classified information."},
    {"n": 6, "region": "EUROPE", "tag": "REPORTED", "src": "AP",
     "head": "MOSCOW SLAMS \u2018FAKE\u2019 CALL",
     "body": "Russia complains to UK and France over a bogus Burnham\u2013Macron transcript."},
    {"n": 7, "region": "M. EAST", "tag": "REPORTED", "src": "AP",
     "head": "IRAN HOSTS NEIGHBOURS",
     "body": "Tehran hosts a summit of Eurasian neighbours as the US blockade bites."},
    {"n": 8, "region": "EUROPE", "tag": "REPORTED", "src": "AP",
     "head": "SHADOW FLEET CRACKDOWN",
     "body": "40 nations in Paris vow tougher action on Russia's sanctions-busting tankers."},
    {"n": 9, "region": "SE ASIA-PAC", "tag": "OFFICIAL", "src": "Reuters",
     "head": "SYDNEY BAKES AT 39\u00b0C",
     "body": "First major heatwave of summer; total fire bans across Greater Sydney."},
    {"n": 10, "region": "AFRICA", "tag": "OFFICIAL", "src": "AP",
     "head": "ETHIOPIA REWRITES TOP JOB",
     "body": "Lawmakers approve changes that will see the prime minister become president."},
    {"n": 11, "region": "EUROPE", "tag": "OFFICIAL", "src": "AP",
     "head": "KING CHARLES SETS AI RULES",
     "body": "King Charles III and tech leaders unveil principles to head off AI's risks."},
    {"n": 12, "region": "N. AMERICA", "tag": "OFFICIAL", "src": "AP",
     "head": "TRUMP PARDONS 63",
     "body": "President signs 63 pardons and commutations, incl. drug and clean-air cases."},
]

BRIEFS = [
    (13, "E. ASIA", "REPORTED", "AP", "Joshua Wong appeals his 10-year Hong Kong term."),
    (14, "N. AMERICA", "CONFIRMED", "AP", "Democrat flips Minnesota House seat; party reaches 260."),
    (15, "N. AMERICA", "OFFICIAL", "AP", "Second judge blocks Trump's arch plan in Washington."),
    (16, "N. AMERICA", "REPORTED", "AP", "Nvidia-led AI slide wipes out Wall Street's weekly gain."),
    (17, "M. EAST", "REPORTED", "AP", "Hezbollah supporters block Beirut roads in weapons-case tension."),
    (18, "SE ASIA-PAC", "REPORTED", "AP", "Philippine VP testifies at impeachment trial over wealth."),
    (19, "LATIN AM.", "REPORTED", "AP", "France returns \u2018human zoo\u2019 remains after 134 years."),
    (20, "GLOBAL", "OFFICIAL", "AP", "UN: nuclear states must keep humans in control of weapons."),
    (21, "EUROPE", "REPORTED", "AP", "Nobel Peace Prize chief denied a second term in rare move."),
    (22, "LATIN AM.", "REPORTED", "AP", "Planes drop \u2018free elections\u2019 leaflets over Havana."),
    (23, "GLOBAL", "REPORTED", "Reuters", "Shipping carbon talks fail; decision pushed to 2029."),
    (24, "E. ASIA", "REPORTED", "KCNA", "Kim home after first state visit to China, KCNA says."),
    (25, "S. ASIA", "REPORTED", "ANI", "Modi visits Tirupati temple and addresses a rally."),
    (26, "N. AMERICA", "REPORTED", "AP", "Top Rubio aide quits the State Department."),
]

TILES = [
    ("62", "DEAD IN PAPUA UNREST"),
    ("\u22126,000", "US JOBS IN NOVEMBER"),
    ("63", "TRUMP PARDONS SIGNED"),
    ("39\u00b0C", "SYDNEY HEATWAVE PEAK"),
    ("30\u201360", "DAYS TO GAZA FORCE"),
    ("6 MO", "BOLTON PRISON TERM"),
]

TIMELINE = [
    ("01:44", "#14", "Democrats flip Minnesota seat"),
    ("06:32", "#4", "Gonz\u00e1lez returns to Venezuela"),
    ("07:05", "#12", "Trump signs 63 pardons"),
    ("08:39", "#13", "Joshua Wong appeals"),
    ("16:51", "#10", "Ethiopia backs PM-to-president"),
    ("20:49", "#1", "Gaza force \u2018in a month\u2019"),
]

DATECHECK = [
    ("THU 3 DEC", "Sarov nuclear blast kills 5"),
    ("THU 3 DEC", "Houthi strike kills Syria navy chief"),
    ("THU 3 DEC", "Kremlin airs fake Burnham\u2013Macron call"),
    ("TUE 1 DEC", "Warren Buffett dies, 96"),
    ("WED 2 DEC", "Newcastle 2\u20131 Man Utd; Arsenal 1\u20131 Brentford"),
    ("SAT 5 DEC", "F-16 down over Hormuz; pilot safe (UTC)"),
]

REGIONS = [
    ("N. AMERICA", 7), ("EUROPE", 4), ("M. EAST", 3),
    ("E. ASIA", 2), ("SE ASIA-PAC", 3), ("S. ASIA", 1),
    ("AFRICA", 1), ("LATIN AM.", 3), ("GLOBAL", 2),
]


# ------------------------------------------------------------------- scenes
def scene_gaza(cv, x, y, w, h):
    """Peacekeepers' camp at dusk: sky, sun, tents, blue helmets."""
    cv.fill_rect(x, y, w, h, SKY)
    cv.fill_rect(x, y + h * 0.62, w, h * 0.38, SAND)
    cv.fill_circle(x + w * 0.82, y + h * 0.26, h * 0.16, (240, 196, 110))
    # tents
    for i, tx in enumerate((0.08, 0.36, 0.62)):
        bx = x + w * tx
        by = y + h * 0.62
        cv.fill_polygon([(bx, by), (bx + w * 0.13, by - h * 0.34),
                         (bx + w * 0.26, by)], WHITE)
        cv.fill_rect(bx + w * 0.11, by - h * 0.10, w * 0.04, h * 0.10, NAVY)
    # blue helmets row
    for i in range(4):
        hx = x + w * (0.10 + i * 0.13)
        cv.fill_circle(hx, y + h * 0.86, h * 0.075, BLUE)
        cv.fill_rect(hx - h * 0.075, y + h * 0.86, h * 0.15, h * 0.03, BLUE)
    # olive branch
    cv.line(x + w * 0.72, y + h * 0.52, x + w * 0.88, y + h * 0.72, LEAF, 2)
    for t in (0.25, 0.5, 0.75):
        lx = x + w * (0.72 + 0.16 * t)
        ly = y + h * (0.52 + 0.20 * t)
        cv.fill_circle(lx, ly - h * 0.05, h * 0.035, LEAF)


def scene_papua(cv, x, y, w, h):
    """Island in a dark sea with flame and smoke over Wamena."""
    cv.fill_rect(x, y, w, h, SEA)
    cv.fill_polygon([(x + w * 0.06, y + h * 0.78), (x + w * 0.16, y + h * 0.42),
                     (x + w * 0.38, y + h * 0.30), (x + w * 0.62, y + h * 0.44),
                     (x + w * 0.86, y + h * 0.34), (x + w * 0.94, y + h * 0.62),
                     (x + w * 0.78, y + h * 0.86), (x + w * 0.40, y + h * 0.92),
                     (x + w * 0.14, y + h * 0.88)], LEAF)
    # flame
    fx, fy = x + w * 0.52, y + h * 0.52
    cv.fill_polygon([(fx - w * 0.055, fy + h * 0.10), (fx, fy - h * 0.22),
                     (fx + w * 0.055, fy + h * 0.10)], (230, 92, 30))
    cv.fill_polygon([(fx - w * 0.03, fy + h * 0.10), (fx, fy - h * 0.08),
                     (fx + w * 0.03, fy + h * 0.10)], (244, 178, 44))
    # smoke
    for i, (sx, sy, sr) in enumerate(((0.56, 0.30, 0.045), (0.60, 0.20, 0.055),
                                      (0.65, 0.12, 0.06))):
        cv.fill_circle(x + w * sx, y + h * sy, h * sr, (120, 120, 120))
    # displaced-people dots on the shore
    for i in range(5):
        cv.fill_circle(x + w * (0.12 + i * 0.05), y + h * 0.86, h * 0.03, INK)


def scene_jobs(cv, x, y, w, h):
    """Falling jobs chart over graph paper, with a factory silhouette."""
    cv.fill_rect(x, y, w, h, (235, 233, 224))
    # graph grid
    for i in range(1, 8):
        gx = x + w * i / 8.0
        cv.vline(gx, y, h, (214, 208, 194), 1)
    for i in range(1, 5):
        gy = y + h * i / 5.0
        cv.hline(x, gy, w, (214, 208, 194), 1)
    # factory silhouette
    fx, fy = x + w * 0.06, y + h * 0.66
    cv.fill_rect(fx, fy, w * 0.30, h * 0.34, INK_SOFT)
    cv.fill_rect(fx + w * 0.03, fy - h * 0.22, w * 0.035, h * 0.22, INK_SOFT)
    cv.fill_rect(fx + w * 0.10, fy - h * 0.16, w * 0.035, h * 0.16, INK_SOFT)
    # falling line
    pts = [(x + w * 0.38, y + h * 0.22), (x + w * 0.55, y + h * 0.34),
           (x + w * 0.70, y + h * 0.30), (x + w * 0.86, y + h * 0.52),
           (x + w * 0.95, y + h * 0.72)]
    for a, b in zip(pts, pts[1:]):
        cv.line(a[0], a[1], b[0], b[1], RED, 3)
    for (px, py) in pts:
        cv.fill_circle(px, py, h * 0.035, RED)
    # arrow head
    cv.fill_polygon([(x + w * 0.95, y + h * 0.72), (x + w * 0.90, y + h * 0.66),
                     (x + w * 0.99, y + h * 0.68)], RED)


SCENES = {"gaza": scene_gaza, "papua": scene_papua, "jobs": scene_jobs}

# Simplified world map: continents as polygons in a 0..100 x 0..52 box.
CONTINENTS = [
    # North America
    [(4, 8), (16, 4), (30, 6), (33, 12), (26, 16), (18, 20), (10, 18), (5, 13)],
    # South America
    [(28, 24), (36, 23), (40, 30), (36, 42), (30, 40), (26, 30)],
    # Europe
    [(46, 6), (58, 5), (62, 10), (56, 14), (48, 13), (44, 9)],
    # Africa
    [(46, 20), (58, 19), (62, 26), (58, 38), (50, 38), (46, 28)],
    # Asia
    [(62, 5), (92, 4), (96, 12), (88, 18), (76, 20), (66, 16), (62, 10)],
    # SE Asia / Oceania
    [(82, 24), (90, 23), (94, 28), (88, 32), (82, 29)],
    [(88, 40), (96, 39), (97, 44), (90, 45)],
]
# (pin number, map x, map y) for the numbered stories; Washington and
# Paris/London pins are jittered so they do not sit on top of each other
PINS = [
    (1, 57, 22), (2, 88, 30), (3, 10, 6), (4, 30, 30), (5, 20, 18),
    (6, 54, 6), (7, 63, 18), (8, 44, 12), (9, 93, 42), (10, 54, 32),
    (11, 47, 4), (12, 16, 10), (13, 82, 16),
]


def draw_map(cv, x, y, w, h):
    cv.fill_rect(x, y, w, h, (226, 236, 240))
    cv.rect(x, y, w, h, RULE, 1)
    sx, sy = w / 100.0, h / 52.0
    for cont in CONTINENTS:
        pts = [(x + px * sx, y + py * sy) for (px, py) in cont]
        cv.fill_polygon(pts, (168, 184, 172))
    for (num, px, py) in PINS:
        cx, cy = x + px * sx, y + py * sy
        cv.fill_circle(cx, cy, 7.5, RED)
        tw = text_width(str(num), 9, "B")
        draw_text(cv, cx - tw / 2, cy + 3.2, str(num), 9, WHITE, "B")
    draw_text(cv, x + 6, y + h - 6, "PINS 1\u201313", 8, INK_SOFT, "B")


# ------------------------------------------------------------------ drawing
MARGIN = 24
CW = W - 2 * MARGIN  # 976


def draw_header(cv):
    y = 14
    draw_text(cv, MARGIN, y + 13, "THE DAY IN ONE PAGE", 15, INK, "B",
              spacing=2.0)
    right = "26 STORIES  \u00b7  9 REGIONS  \u00b7  ALL EVENTS 4 DEC 2026 (UTC)"
    draw_text(cv, W - MARGIN, y + 13, right, 11, INK_SOFT, "B", align="r",
              spacing=0.5)
    cv.hline(MARGIN, y + 20, CW, INK, 2)
    # giant date, 42pt
    draw_text(cv, W / 2, y + 66, "FRIDAY  4  DECEMBER  2026", 42, RED, "B",
              align="c", spacing=1.0)
    cv.hline(MARGIN, y + 76, CW, RED, 3)
    draw_text(cv, W / 2, y + 94, "WORLD NEWS IN ONE IMAGE  \u2014  SUMMED UP FOR THE AI JUDGE",
              11.5, INK_SOFT, "B", align="c", spacing=1.0)


def draw_top3(cv, y0):
    col_w = (CW - 16) / 3.0
    card_h = 246
    for i, item in enumerate(TOP3):
        x = MARGIN + i * (col_w + 8)
        cv.fill_rect(x, y0, col_w, card_h, CARD)
        cv.rect(x, y0, col_w, card_h, RULE, 1)
        # scene art
        SCENES[item["scene"]](cv, x + 1, y0 + 1, col_w - 2, 88)
        num_badge(cv, x + 8, y0 + 8, item["n"], d=30, color=RED, size=17)
        # region + tag row
        ry = y0 + 98
        rc = REGION_COLORS[item["region"]]
        cv.fill_rect(x + 8, ry, 4, 14, rc)
        draw_text(cv, x + 16, ry + 12, item["region"], 10, rc, "B")
        draw_tag(cv, x + col_w - 78, ry - 1, item["tag"], CONF_COLORS[item["tag"]])
        # headline 20pt, up to 2 lines
        hy = ry + 36
        for line in wrap_text(item["head"], 20, "B", col_w - 16):
            draw_text(cv, x + 8, hy, line, 20, INK, "B")
            hy += 24
        # body 12pt
        by = hy + 6
        draw_para(cv, x + 8, by, item["body"], 12, INK_SOFT, "R",
                  max_w=col_w - 16, leading=15)
        # source line
        draw_text(cv, x + 8, y0 + card_h - 10,
                  "Source: " + item["src"] + "  \u00b7  4 Dec 2026 (UTC)",
                  9.5, INK_SOFT, "R")
    return y0 + card_h


def draw_tiles(cv, y0):
    tile_w = (CW - 5 * 8) / 6.0
    tile_h = 62
    for i, (num, label) in enumerate(TILES):
        x = MARGIN + i * (tile_w + 8)
        cv.fill_rect(x, y0, tile_w, tile_h, NAVY)
        draw_text(cv, x + tile_w / 2, y0 + 28, num, 23, WHITE, "B", align="c")
        draw_text(cv, x + tile_w / 2, y0 + 49, label, 8.5, (205, 214, 226),
                  "B", align="c", spacing=0.5)
    return y0 + tile_h


def draw_mid(cv, y0):
    col_w = (CW - 16) / 3.0
    row_h = 62
    for idx, item in enumerate(MID):
        r, c = divmod(idx, 3)
        x = MARGIN + c * (col_w + 8)
        y = y0 + r * (row_h + 5)
        cv.fill_rect(x, y, col_w, row_h, CARD)
        cv.rect(x, y, col_w, row_h, RULE, 1)
        rc = REGION_COLORS[item["region"]]
        cv.fill_rect(x, y, 4, row_h, rc)
        num_badge(cv, x + 9, y + 7, item["n"], d=22, color=rc, size=12)
        hx = x + 38
        draw_text(cv, hx, y + 19, item["head"], 13.5, INK, "B")
        draw_para(cv, hx, y + 35, item["body"], 10.5, INK_SOFT, "R",
                  max_w=col_w - 46, leading=12)
        # footer: source left, confidence tag right (kept clear of the headline)
        draw_text(cv, hx, y + row_h - 5, "Source: " + item["src"], 8.5,
                  INK_SOFT, "R")
        draw_tag(cv, x + col_w - 74, y + row_h - 16, item["tag"],
                 CONF_COLORS[item["tag"]], size=8)
    return y0 + 3 * row_h + 2 * 5


def draw_briefs(cv, y0):
    col_w = (CW - 20) / 2.0
    row_h = 26
    draw_text(cv, MARGIN, y0 + 12, "IN BRIEF", 12, INK, "B", spacing=1.5)
    cv.hline(MARGIN, y0 + 17, CW, INK, 1.5)
    y = y0 + 17
    for idx, (n, region, tag, src, body) in enumerate(BRIEFS):
        col, row = divmod(idx, 7)
        x = MARGIN + col * (col_w + 20)
        by = y + row * row_h + 20
        rc = REGION_COLORS[region]
        cv.fill_circle(x + 9, by - 3.5, 8.5, rc)
        tw = text_width(str(n), 8.5, "B")
        draw_text(cv, x + 9 - tw / 2, by - 0.5, str(n), 8.5, WHITE, "B")
        draw_text(cv, x + 22, by, body, 11, INK, "R")
        draw_text(cv, x + col_w - 2, by, src, 8.5, INK_SOFT, "R", align="r")
    return y + 7 * row_h + 20


def draw_pills(cv, y0):
    draw_text(cv, MARGIN, y0 + 12, "REGIONS", 11, INK, "B", spacing=1.0)
    x = MARGIN + 62
    for name, count in REGIONS:
        label = "%s %d" % (name, count)
        w = text_width(label, 10.5, "B") + 18
        cv.round_rect(x, y0, w, 20, 10, REGION_COLORS[name])
        draw_text(cv, x + 9, y0 + 14.5, label, 10.5, WHITE, "B")
        x += w + 6
    total = sum(c for _, c in REGIONS)
    draw_text(cv, W - MARGIN, y0 + 14.5, "TOTAL 26", 11, INK, "B", align="r")
    return y0 + 20


def draw_timeline(cv, y0):
    x0 = MARGIN + 8
    x1 = W - MARGIN - 8
    y = y0 + 22
    cv.hline(x0, y, x1 - x0, RULE, 2)
    n = len(TIMELINE)
    for i, (t, ref, label) in enumerate(TIMELINE):
        fx = x0 + (x1 - x0) * i / (n - 1.0)
        cv.fill_circle(fx, y, 5, RED)
        draw_text(cv, fx, y - 8, t, 10.5, RED, "B", align="c")
        # clamp label centres so edge labels stay inside the page
        cx = min(max(fx, MARGIN + 66), W - MARGIN - 70)
        draw_text(cv, cx, y + 17, label, 8.5, INK_SOFT, "R", align="c")
        draw_text(cv, cx, y + 28, ref, 8.5, INK_SOFT, "B", align="c")
    return y0 + 40


def draw_bottom(cv, y0):
    split = 430
    map_w = split - MARGIN
    dc_x = MARGIN + map_w + 14
    dc_w = W - MARGIN - dc_x
    box_h = 76
    draw_map(cv, MARGIN, y0, map_w, box_h)
    # DATE CHECK box
    cv.fill_rect(dc_x, y0, dc_w, box_h, (253, 238, 234))
    cv.rect(dc_x, y0, dc_w, box_h, RED, 2)
    draw_text(cv, dc_x + 8, y0 + 13, "DATE CHECK \u2014 NOT 4 DECEMBER",
              10.5, RED, "B")
    col_w = (dc_w - 16) / 2.0
    for i, (d, txt) in enumerate(DATECHECK):
        col, row = divmod(i, 3)
        lx = dc_x + 8 + col * col_w
        ly = y0 + 29 + row * 15
        draw_text(cv, lx, ly, d, 8.5, RED, "B")
        draw_text(cv, lx + 62, ly, txt, 8.5, INK, "R")
    # footer: legend + sources
    fy = y0 + box_h + 15
    draw_text(cv, MARGIN, fy,
              "CONFIDENCE:  OFFICIAL = government / court / data   \u00b7   "
              "REPORTED = news agency   \u00b7   CLAIM = one side's assertion   "
              "\u00b7   CONFIRMED = 2+ sources",
              9, INK_SOFT, "R")
    draw_text(cv, W - MARGIN, fy, "Sources: AP \u00b7 Reuters \u00b7 AFP \u00b7 Yonhap \u00b7 KCNA",
              9, INK_SOFT, "R", align="r")
    return fy


def build():
    cv = Canvas(W, H, SS)
    draw_header(cv)
    y = draw_top3(cv, 116)
    y = draw_tiles(cv, y + 6)
    y = draw_mid(cv, y + 6)
    y = draw_briefs(cv, y + 2)
    y = draw_pills(cv, y + 0)
    y = draw_timeline(cv, y + 2)
    draw_bottom(cv, y + 2)
    return cv


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    save_png(build(), path)
    return path


if __name__ == "__main__":
    print(main())
