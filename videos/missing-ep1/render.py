#!/usr/bin/env python3
"""MISSING - Part 1: 2D stickman thriller short, rendered frame-by-frame with cairo.

Usage:
  python3 render.py                 # full render -> missing_part1.mp4 (needs audio.wav, see audio.py)
  python3 render.py --stills        # a few preview PNGs into ./stills
  python3 render.py --stills 12.5 40 # specific global times
"""
import math
import os
import subprocess
import sys
from multiprocessing import Pool

import cairo
import numpy as np

W, H, FPS = 1080, 1920, 30
DUR = 118.0
N = int(DUR * FPS)
PI = math.pi
HOOK = 5.0      # global seconds of "what if" hook; everything after is story time T = global - 1

LINE = (0.88, 0.88, 0.90)
RED = (0.88, 0.10, 0.12)
TEAL = (0.10, 0.64, 0.64)
WARM = (1.0, 0.80, 0.50)
BLUE = (0.45, 0.65, 1.0)
HEADFILL = (0.05, 0.05, 0.07)


# ----------------------------------------------------------------------------- utils
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, t):
    return a + (b - a) * t


def ss(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    t = clamp((x - a) / (b - a))
    return t * t * (3 - 2 * t)


def hsh(i, j=0.0):
    v = math.sin(i * 12.9898 + j * 78.233) * 43758.5453
    return v - math.floor(v)


def flicker(T, seed, rate=9.0, p=0.08):
    """1.0 mostly, randomly dips."""
    k = math.floor(T * rate)
    return 0.25 if hsh(k, seed) < p else 1.0


def lightning(T, strikes):
    v = 0.0
    for t0, amp in strikes:
        for dt, a in ((0.0, 1.0), (0.16, 0.7), (0.32, 0.45)):
            x = T - (t0 + dt)
            if x >= 0:
                v += amp * a * math.exp(-x * 9.0)
    return min(v, 1.0)


def rrect(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -PI / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, PI / 2)
    ctx.arc(x + r, y + h - r, r, PI / 2, PI)
    ctx.arc(x + r, y + r, r, PI, 1.5 * PI)
    ctx.close_path()


def font(ctx, size, family="Inter", bold=True):
    ctx.select_font_face(family, cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)


def text_c(ctx, s, x, y, size, color, alpha=1.0, family="Inter", bold=True, spacing=0.0):
    font(ctx, size, family, bold)
    if spacing:
        widths = [ctx.text_extents(ch).x_advance for ch in s]
        total = sum(widths) + spacing * (len(s) - 1)
        cx = x - total / 2
        ctx.set_source_rgba(*color, alpha)
        for ch, w in zip(s, widths):
            ctx.move_to(cx, y)
            ctx.show_text(ch)
            cx += w + spacing
        return total
    e = ctx.text_extents(s)
    ctx.move_to(x - e.x_advance / 2, y)
    ctx.set_source_rgba(*color, alpha)
    ctx.show_text(s)
    return e.x_advance


def text_l(ctx, s, x, y, size, color, alpha=1.0, family="Inter", bold=True):
    font(ctx, size, family, bold)
    ctx.move_to(x, y)
    ctx.set_source_rgba(*color, alpha)
    ctx.show_text(s)


def apply_cam(ctx, cx, cy, z, sx=0.0, sy=0.0):
    ctx.translate(W / 2 + sx, H / 2 + sy)
    ctx.scale(z, z)
    ctx.translate(-cx, -cy)


# ----------------------------------------------------------------------------- lighting
def cut(ctx, L):
    kind = L[0]
    if kind == "pt":
        _, x, y, r, st = L
        g = cairo.RadialGradient(x, y, 0, x, y, r)
        g.add_color_stop_rgba(0, 0, 0, 0, st)
        g.add_color_stop_rgba(0.5, 0, 0, 0, st * 0.55)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(g)
        ctx.arc(x, y, r, 0, 2 * PI)
        ctx.fill()
    elif kind == "cone":
        _, x, y, ln, hw, st = L
        g = cairo.RadialGradient(x, y, 0, x, y, ln * 1.05)
        g.add_color_stop_rgba(0, 0, 0, 0, st)
        g.add_color_stop_rgba(0.6, 0, 0, 0, st * 0.7)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(g)
        ctx.move_to(x - 16, y)
        ctx.line_to(x + 16, y)
        ctx.line_to(x + hw, y + ln)
        ctx.line_to(x - hw, y + ln)
        ctx.close_path()
        ctx.fill()
    elif kind == "rect":
        _, x, y, w, h, st = L
        ctx.set_source_rgba(0, 0, 0, st)
        ctx.rectangle(x, y, w, h)
        ctx.fill()
    elif kind == "pool":
        _, x, y, rx, ry, st = L
        ctx.save()
        ctx.translate(x, y)
        ctx.scale(1, ry / rx)
        g = cairo.RadialGradient(0, 0, 0, 0, 0, rx)
        g.add_color_stop_rgba(0, 0, 0, 0, st)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(g)
        ctx.arc(0, 0, rx, 0, 2 * PI)
        ctx.fill()
        ctx.restore()


def darkness(ctx, dark, lights, cam=None):
    ctx.save()
    ctx.push_group()
    ctx.set_source_rgba(0, 0, 0, dark)
    ctx.paint()
    ctx.set_operator(cairo.OPERATOR_DEST_OUT)
    if cam:
        apply_cam(ctx, *cam)
    for L in lights:
        cut(ctx, L)
    ctx.pop_group_to_source()
    ctx.paint()
    ctx.restore()


def glow(ctx, x, y, r, color, a, sx=1.0, sy=1.0):
    if a <= 0.001:
        return
    ctx.save()
    ctx.set_operator(cairo.OPERATOR_ADD)
    ctx.translate(x, y)
    ctx.scale(sx, sy)
    g = cairo.RadialGradient(0, 0, 0, 0, 0, r)
    g.add_color_stop_rgba(0, *color, a)
    g.add_color_stop_rgba(0.35, *color, a * 0.45)
    g.add_color_stop_rgba(1, *color, 0)
    ctx.set_source(g)
    ctx.arc(0, 0, r, 0, 2 * PI)
    ctx.fill()
    ctx.restore()


def cone_haze(ctx, x, y, ln, hw, color, a):
    if a <= 0.001:
        return
    ctx.save()
    ctx.set_operator(cairo.OPERATOR_ADD)
    g = cairo.LinearGradient(x, y, x, y + ln)
    g.add_color_stop_rgba(0, *color, a)
    g.add_color_stop_rgba(1, *color, 0)
    ctx.set_source(g)
    ctx.move_to(x - 16, y)
    ctx.line_to(x + 16, y)
    ctx.line_to(x + hw, y + ln)
    ctx.line_to(x - hw, y + ln)
    ctx.close_path()
    ctx.fill()
    ctx.restore()


# ----------------------------------------------------------------------------- atmosphere
_rng = np.random.default_rng(7)
NR = 260
RAIN = dict(x=_rng.random(NR), ph=_rng.random(NR), sp=1700 + _rng.random(NR) * 900,
            ln=35 + _rng.random(NR) * 60, a=_rng.integers(0, 3, NR))
_GRAIN = None


def grain_surfaces():
    global _GRAIN
    if _GRAIN is None:
        g = np.random.default_rng(11)
        surfs = []
        for _ in range(6):
            v = g.integers(0, 16, (H // 2, W // 2), dtype=np.uint8)
            arr = np.zeros((H // 2, W // 2, 4), dtype=np.uint8)
            arr[..., 0] = v
            arr[..., 1] = v
            arr[..., 2] = v
            arr[..., 3] = 255
            s = cairo.ImageSurface.create_for_data(memoryview(arr), cairo.FORMAT_ARGB32, W // 2, H // 2)
            surfs.append((s, arr))
        _GRAIN = surfs
    return _GRAIN


def rain(ctx, T, amount=1.0, alpha=1.0):
    n = int(NR * amount)
    ctx.save()
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    for bucket, (a, w) in enumerate(((0.13, 1.6), (0.22, 2.0), (0.32, 2.6))):
        ctx.set_line_width(w)
        for i in range(n):
            if RAIN["a"][i] != bucket:
                continue
            sp = RAIN["sp"][i]
            ln = RAIN["ln"][i]
            y = (RAIN["ph"][i] * (H + 300) + sp * T) % (H + 300) - 150
            x = (RAIN["x"][i] * (W + 500) - 0.22 * sp * T) % (W + 500) - 250
            ctx.move_to(x, y)
            ctx.line_to(x + 0.22 * ln, y - ln)
        ctx.set_source_rgba(0.75, 0.82, 0.95, a * alpha)
        ctx.stroke()
    ctx.restore()


def finish(ctx, T, flash=0.0, vig=0.75):
    if flash > 0:
        ctx.set_source_rgba(0.85, 0.9, 1.0, flash * 0.45)
        ctx.paint()
    g = cairo.RadialGradient(W / 2, H / 2, 420, W / 2, H / 2, 1250)
    g.add_color_stop_rgba(0, 0, 0, 0, 0)
    g.add_color_stop_rgba(1, 0, 0, 0, vig)
    ctx.set_source(g)
    ctx.paint()
    surfs = grain_surfaces()
    s, _ = surfs[int(T * FPS) % len(surfs)]
    ctx.save()
    ctx.scale(2, 2)
    ctx.set_operator(cairo.OPERATOR_ADD)
    ctx.set_source_surface(s, 0, 0)
    ctx.paint_with_alpha(0.55)
    ctx.restore()


# ----------------------------------------------------------------------------- captions
def parse_words(text):
    words = []
    hl = False
    for raw in text.split(" "):
        segs = []
        cur = ""
        for ch in raw:
            if ch == "*":
                if cur:
                    segs.append((cur, hl))
                cur = ""
                hl = not hl
            else:
                cur += ch
        if cur:
            segs.append((cur, hl))
        words.append(segs)
    return words


def caption(ctx, text, t0, t1, T, y=1500, size=58, speaker=None, spk_color=TEAL, cps=42, maxw=880):
    if T < t0 or T > t1:
        return
    a = ss(t0, t0 + 0.18, T) * (1 - ss(t1 - 0.22, t1, T))
    reveal = int((T - t0) * cps) + 1
    font(ctx, size)
    space = ctx.text_extents(" ").x_advance
    words = parse_words(text)
    lines, cur, curw = [], [], 0.0
    for w in words:
        ww = sum(ctx.text_extents(s).x_advance for s, _ in w)
        if cur and curw + space + ww > maxw:
            lines.append((cur, curw))
            cur, curw = [], 0.0
        curw = curw + (space if cur else 0) + ww
        cur.append((w, ww))
    if cur:
        lines.append((cur, curw))
    lh = size * 1.25
    boxw = max(lw for _, lw in lines) + 70
    boxh = lh * len(lines) + 44 + (size * 0.75 if speaker else 0)
    top = y - boxh / 2
    pop = 0.94 + 0.06 * ss(t0, t0 + 0.2, T)
    ctx.save()
    ctx.translate(W / 2, y)
    ctx.scale(pop, pop)
    ctx.translate(-W / 2, -y)
    rrect(ctx, W / 2 - boxw / 2, top, boxw, boxh, 26)
    ctx.set_source_rgba(0, 0, 0, 0.62 * a)
    ctx.fill()
    ty = top + 22 + size * 0.95
    if speaker:
        text_c(ctx, speaker, W / 2, top + 22 + size * 0.55, size * 0.5, spk_color, a, spacing=4)
        ty += size * 0.75
        font(ctx, size)
    shown = 0
    for line, lw in lines:
        x = W / 2 - lw / 2
        for w, ww in line:
            for s, hl in w:
                if shown >= reveal:
                    break
                vis = s[: max(0, reveal - shown)]
                shown += len(s)
                ctx.move_to(x, ty)
                ctx.set_source_rgba(*(RED if hl else (1, 1, 1)), a)
                ctx.show_text(vis)
                x += ctx.text_extents(s).x_advance
            shown += 1
            x += space
        ty += lh
    ctx.restore()


def load_captions():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "narration.json")
    caps = []
    if not os.path.exists(path):
        return caps
    import json
    for L in json.load(open(path)):
        if not L.get("text"):
            continue
        n = len(L["text"].replace("*", ""))
        cps = max(12.0, n / max(0.4, L["dur"]) * 1.15)
        end = L["start"] + L["dur"] + L.get("hold", 0.35)
        caps.append((L["text"], L["start"] - 0.08, end, dict(
            y=L.get("y", 1500), size=L.get("size", 58), speaker=L.get("speaker"), cps=cps,
            spk_color=RED if L.get("spk") == "red" else TEAL)))
    return caps


CAPTIONS = load_captions()


def series_label(ctx, a):
    if a <= 0:
        return
    ctx.set_source_rgba(*RED, a)
    ctx.arc(W / 2 - 178, 312, 9, 0, 2 * PI)
    ctx.fill()
    text_c(ctx, "MISSING · PART 1", W / 2 + 14, 324, 34, (1, 1, 1), a * 0.8, spacing=3)


# ----------------------------------------------------------------------------- characters
def blink(T, seed):
    return False  # no eyes in this series; kept for future use


def draw_face(ctx, hx, hy, HR, facing, fc, color, show_brows=True):
    """No eyes by design: expression lives in brows + mouth."""
    bt = fc.get("bt", 0.0)     # brow tilt: + worried (inner up), - angry
    br = fc.get("br", 0.0)     # brow raise
    mc = fc.get("mc", 0.0)     # mouth curve: + smile, - frown
    mo = fc.get("mo", 0.0)     # mouth open
    mw = fc.get("mw", 0.0)     # mouth wavy (fear)
    look = fc.get("look", 0.0)  # shifts features sideways
    fx = HR * 0.24 * facing + look * HR * 0.12
    lw = max(2.0, HR * 0.12)
    ctx.set_line_width(lw)
    ctx.set_source_rgb(*color)
    if show_brows:
        for sg in (-1, 1):
            ex = hx + fx + sg * HR * 0.34 * (0.85 if facing else 1.0)
            base = hy - HR * 0.12 - br * HR * 0.16
            ix, ox = ex - sg * HR * 0.14, ex + sg * HR * 0.2
            iy, oy = base - bt * HR * 0.15, base + bt * HR * 0.07
            ctx.move_to(ox, oy)
            ctx.line_to(ix, iy)
            ctx.stroke()
    mx, my = hx + fx, hy + HR * 0.40
    mwid = HR * 0.46
    if fc.get("nomouth"):
        return
    if mo > 0.05:
        ctx.save()
        ctx.translate(mx, my + HR * 0.04)
        ctx.scale(HR * 0.13 + HR * 0.04 * mo, HR * 0.05 + HR * 0.17 * mo)
        ctx.arc(0, 0, 1, 0, 2 * PI)
        ctx.restore()
        ctx.set_source_rgb(0, 0, 0)
        ctx.fill_preserve()
        ctx.set_source_rgb(*color)
        ctx.stroke()
    elif mw > 0.05:
        n = 7
        for i in range(n):
            x = mx - mwid / 2 + mwid * i / (n - 1)
            y = my + (HR * 0.06 * mw if i % 2 else -HR * 0.03 * mw)
            ctx.line_to(x, y) if i else ctx.move_to(x, y)
        ctx.stroke()
    else:
        ctx.move_to(mx - mwid / 2, my - mc * HR * 0.07)
        ctx.curve_to(mx - mwid / 6, my + mc * HR * 0.22, mx + mwid / 6, my + mc * HR * 0.22,
                     mx + mwid / 2, my - mc * HR * 0.07)
        ctx.stroke()


def scale_col(c, k):
    return tuple(v * k for v in c)


def stick(ctx, x, yg, s=1.0, facing=1, walk_p=0.0, walk_amt=0.0, arms=None, legs=None,
          hip_y=None, lean=0.0, face=None, acc=(), T=0.0, color=LINE, lw=7.0, wind=1.0):
    TH = SH = 72 * s
    UA, LA = 56 * s, 54 * s
    TORSO = 118 * s
    HR = 34 * s
    f = facing if facing != 0 else 1
    face = face or {}

    if legs is None:
        if walk_amt > 0:
            legs = []
            for ph in (walk_p, walk_p + PI):
                at = 0.42 * math.sin(ph) * walk_amt
                ash = at - 0.75 * walk_amt * max(0.0, math.cos(ph))
                legs.append((at, ash))
        else:
            legs = [(0.07, 0.03), (-0.07, -0.03)] if facing != 0 else [(0.1, 0.05), (0.1, 0.05)]
    ldirs = [f, f] if facing != 0 else [-1, 1]
    ext = [TH * math.cos(a) + SH * math.cos(b) for a, b in legs]
    hy = hip_y if hip_y is not None else yg - max(ext)
    hip = (x, hy)
    neck = (x + math.sin(lean) * TORSO * f, hy - math.cos(lean) * TORSO)
    head = (neck[0] + math.sin(lean) * HR * 1.2 * f, neck[1] - HR * 1.15)
    sh = (lerp(neck[0], hip[0], 0.1), lerp(neck[1], hip[1], 0.1))

    if arms is None:
        if walk_amt > 0:
            arms = []
            for ph in (walk_p + PI, walk_p):
                ua = 0.45 * math.sin(ph) * walk_amt
                arms.append((ua, ua + 0.35 * walk_amt + 0.1))
        else:
            arms = [(0.14, 0.2), (0.14, 0.2)] if facing == 0 else [(-0.08, 0.05), (0.1, 0.25)]
    adirs = [f, f] if facing != 0 else [-1, 1]

    def vec(a, d, L):
        return (math.sin(a) * d * L, math.cos(a) * L)

    knees, feet, elbows, hands = [], [], [], []
    for (a, b), d in zip(legs, ldirs):
        v1 = vec(a, d, TH)
        k = (hip[0] + v1[0], hip[1] + v1[1])
        v2 = vec(b, d, SH)
        knees.append(k)
        feet.append((k[0] + v2[0], k[1] + v2[1]))
    for (a, b), d in zip(arms, adirs):
        v1 = vec(a, d, UA)
        e = (sh[0] + v1[0], sh[1] + v1[1])
        v2 = vec(b, d, LA)
        elbows.append(e)
        hands.append((e[0] + v2[0], e[1] + v2[1]))

    W_ = lw * s
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    def seg(pts, col, w=W_):
        ctx.set_line_width(w)
        ctx.set_source_rgb(*col)
        ctx.move_to(*pts[0])
        for p in pts[1:]:
            ctx.line_to(*p)
        ctx.stroke()

    back = scale_col(color, 0.72) if facing != 0 else color
    nx, ny = neck

    # scarf tails behind body
    if "scarf" in acc and facing != 0:
        for k, off in enumerate((0.0, 0.35)):
            pts = [(nx, ny + HR * 0.05)]
            for i in range(1, 6):
                pts.append((nx - f * i * HR * 0.30 * wind,
                            ny + HR * (0.1 + off * 0.3) + i * HR * (0.16 + off * 0.08)
                            + math.sin(T * 9 - i * 0.9 + k) * HR * 0.13 * i / 5 * wind))
            seg(pts, scale_col(RED, 0.8 if k else 1.0), W_ * 1.5)

    seg([hip, knees[0], feet[0]], back)
    seg([sh, elbows[0], hands[0]], back)
    seg([hip, neck], color)
    seg([hip, knees[1], feet[1]], color)

    if "coat" in acc:
        ctx.move_to(nx - HR * 0.6, ny + HR * 0.25)
        ctx.line_to(nx + HR * 0.6, ny + HR * 0.25)
        ctx.line_to(hip[0] + HR * 1.0, hip[1] + TH * 0.95)
        ctx.line_to(hip[0] - HR * 1.0, hip[1] + TH * 0.95)
        ctx.close_path()
        ctx.set_source_rgb(0.06, 0.06, 0.075)
        ctx.fill_preserve()
        ctx.set_source_rgb(*scale_col(color, 0.8))
        ctx.set_line_width(W_ * 0.5)
        ctx.stroke()
        seg([(nx - HR * 0.35, ny + HR * 0.2), (nx, ny + HR * 1.0), (nx + HR * 0.35, ny + HR * 0.2)],
            scale_col(color, 0.8), W_ * 0.5)

    if "scarf" in acc:
        if facing == 0:
            pts = [(nx + HR * 0.25, ny + HR * 0.05)]
            for i in range(1, 5):
                pts.append((nx + HR * 0.3 + math.sin(T * 6 + i) * HR * 0.06 * i,
                            ny + HR * 0.05 + i * HR * 0.26))
            seg(pts, RED, W_ * 1.5)
        seg([(nx - HR * 0.5, ny - HR * 0.02), (nx, ny + HR * 0.08), (nx + HR * 0.5, ny - HR * 0.02)],
            RED, W_ * 2.3)

    # head
    hx, hyy = head
    ctx.arc(hx, hyy, HR, 0, 2 * PI)
    ctx.set_source_rgb(*HEADFILL)
    ctx.fill_preserve()
    ctx.set_line_width(W_)
    ctx.set_source_rgb(*color)
    ctx.stroke()

    if "beanie" in acc:
        cy = hyy - HR * 0.12
        ctx.arc(hx, cy, HR * 1.06, PI * 1.12, PI * 1.88)
        ctx.close_path()
        ctx.set_source_rgb(*TEAL)
        ctx.fill()
        by = cy + HR * 1.06 * math.sin(PI * 1.12)
        rrect(ctx, hx - HR * 1.0, by - HR * 0.08, HR * 2.0, HR * 0.22, HR * 0.08)
        ctx.set_source_rgb(*scale_col(TEAL, 0.65))
        ctx.fill()
        ctx.arc(hx + f * HR * 0.1, cy - HR * 1.1, HR * 0.22, 0, 2 * PI)
        ctx.set_source_rgb(*scale_col(TEAL, 1.15))
        ctx.fill()

    is_watcher = "fedora" in acc
    draw_face(ctx, hx, hyy, HR, facing, face, color, show_brows=not is_watcher)

    if "glasses" in acc:
        fx = HR * 0.24 * facing
        ctx.set_line_width(max(2.0, W_ * 0.45))
        ctx.set_source_rgb(*color)
        gy = hyy - HR * 0.0
        for sg in (-1, 1):
            ex = hx + fx + sg * HR * 0.34 * (0.85 if facing else 1.0)
            ctx.new_sub_path()
            ctx.arc(ex, gy, HR * 0.21, 0, 2 * PI)
            ctx.set_source_rgba(0.35, 0.55, 0.6, 0.55)
            ctx.fill_preserve()
            ctx.set_source_rgb(*color)
            ctx.stroke()
            ctx.move_to(ex - HR * 0.1, gy + HR * 0.04)
            ctx.line_to(ex + HR * 0.02, gy - HR * 0.1)
            ctx.set_source_rgba(1, 1, 1, 0.85)
            ctx.stroke()
            ctx.set_source_rgb(*color)
        ctx.move_to(hx + fx - HR * 0.1, gy)
        ctx.line_to(hx + fx + HR * 0.1, gy)
        ctx.stroke()

    if is_watcher:
        by = hyy - HR * 0.08
        # brim shadow over upper face
        ctx.save()
        ctx.arc(hx, hyy, HR * 0.95, 0, 2 * PI)
        ctx.clip()
        g = cairo.LinearGradient(0, by, 0, by + HR * 0.55)
        g.add_color_stop_rgba(0, 0, 0, 0, 0.95)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(g)
        ctx.paint()
        ctx.restore()
        ctx.move_to(hx - HR * 0.85, by)
        ctx.line_to(hx - HR * 0.72, hyy - HR * 1.3)
        ctx.line_to(hx, hyy - HR * 1.16)
        ctx.line_to(hx + HR * 0.72, hyy - HR * 1.3)
        ctx.line_to(hx + HR * 0.85, by)
        ctx.close_path()
        ctx.set_source_rgb(0.04, 0.04, 0.05)
        ctx.fill_preserve()
        ctx.set_line_width(W_ * 0.6)
        ctx.set_source_rgb(*color)
        ctx.stroke()
        seg([(hx - HR * 0.82, by - HR * 0.2), (hx + HR * 0.82, by - HR * 0.2)], (0.35, 0.06, 0.07), W_ * 0.9)
        seg([(hx - HR * 1.65, by + HR * 0.04), (hx + HR * 1.65, by + HR * 0.04)], color, W_ * 1.1)

    seg([sh, elbows[1], hands[1]], color)
    return dict(head=head, HR=HR, hands=hands, neck=neck, hip=hip, f=f, s=s)


# ----------------------------------------------------------------------------- props
def poster(ctx, cx, cy, w, h, rot=0.0, wet=1.0, figure=0.07):
    ctx.save()
    ctx.translate(cx, cy)
    ctx.rotate(rot)
    # shadow
    rrect(ctx, -w / 2 + w * 0.02, -h / 2 + w * 0.03, w, h, w * 0.01)
    ctx.set_source_rgba(0, 0, 0, 0.5)
    ctx.fill()
    ctx.rectangle(-w / 2, -h / 2, w, h)
    ctx.set_source_rgb(0.80, 0.78, 0.70)
    ctx.fill()
    # wet blotches & drips
    for i in range(7):
        bx = (hsh(i, 1) - 0.5) * w * 0.8
        by = (hsh(i, 2) - 0.5) * h * 0.8
        ctx.save()
        ctx.translate(bx, by)
        ctx.scale(1, 1.8)
        ctx.arc(0, 0, w * (0.05 + 0.1 * hsh(i, 3)), 0, 2 * PI)
        ctx.restore()
        ctx.set_source_rgba(0.45, 0.43, 0.36, 0.18 * wet)
        ctx.fill()
    ctx.set_line_width(max(1, w * 0.006))
    for i in range(9):
        dx = (hsh(i, 5) - 0.5) * w * 0.9
        ctx.move_to(dx, -h / 2 + h * hsh(i, 6) * 0.3)
        ctx.line_to(dx + w * 0.01, -h / 2 + h * (0.5 + hsh(i, 7) * 0.5))
        ctx.set_source_rgba(0.4, 0.38, 0.32, 0.25 * wet)
        ctx.stroke()
    # tape
    for sx in (-1, 1):
        ctx.save()
        ctx.translate(sx * w * 0.38, -h / 2 + w * 0.02)
        ctx.rotate(sx * 0.5)
        ctx.rectangle(-w * 0.09, -w * 0.03, w * 0.18, w * 0.06)
        ctx.set_source_rgba(0.85, 0.85, 0.75, 0.5)
        ctx.fill()
        ctx.restore()
    ink = (0.07, 0.07, 0.08)
    text_c(ctx, "MISSING", 0, -h * 0.33, w * 0.2, ink, family="Inter Black", bold=False)
    # photo
    pw, ph = w * 0.62, h * 0.36
    py = -h * 0.10
    ctx.rectangle(-pw / 2, py - ph / 2, pw, ph)
    g = cairo.LinearGradient(0, py - ph / 2, 0, py + ph / 2)
    g.add_color_stop_rgb(0, 0.30, 0.31, 0.33)
    g.add_color_stop_rgb(1, 0.16, 0.17, 0.19)
    ctx.set_source(g)
    ctx.fill()
    ctx.save()
    ctx.rectangle(-pw / 2, py - ph / 2, pw, ph)
    ctx.clip()
    s2 = ph / 300.0 * 1.6
    # background of the photo: the same streetlight... and someone standing behind him
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_source_rgb(0.12, 0.12, 0.14)
    ctx.set_line_width(pw * 0.025)
    ctx.move_to(-pw * 0.36, py + ph / 2)
    ctx.line_to(-pw * 0.36, py - ph * 0.38)
    ctx.line_to(-pw * 0.27, py - ph * 0.42)
    ctx.stroke()
    ctx.arc(-pw * 0.25, py - ph * 0.40, pw * 0.03, 0, 2 * PI)
    ctx.set_source_rgb(0.55, 0.52, 0.42)
    ctx.fill()
    ctx.set_line_width(max(0.6, pw * 0.003))
    ctx.set_source_rgba(0.6, 0.6, 0.65, 0.35)
    for i in range(18):
        rx = (hsh(i, 41) - 0.5) * pw
        ry = py + (hsh(i, 42) - 0.5) * ph
        ctx.move_to(rx, ry)
        ctx.line_to(rx + pw * 0.012, ry - ph * 0.06)
    ctx.stroke()
    if figure > 0:
        ctx.push_group()
        stick(ctx, pw * 0.31, py + ph * 0.5 + ph * 0.02, s=s2 * 0.42, facing=0, acc=("fedora", "coat"),
              face=dict(nomouth=True), color=(0.5, 0.5, 0.55), T=0, wind=0)
        ctx.pop_group_to_source()
        ctx.paint_with_alpha(figure)
    stick(ctx, 0, py - ph * 0.06 + 301 * s2, s=s2, facing=0, face=dict(mc=0.35, br=0.1),
          acc=("scarf",), color=(0.86, 0.86, 0.86), arms=[(0.1, 0.1), (0.1, 0.1)], T=0, wind=0)
    ctx.restore()
    ctx.rectangle(-pw / 2, py - ph / 2, pw, ph)
    ctx.set_line_width(max(1, w * 0.006))
    ctx.set_source_rgb(*ink)
    ctx.stroke()
    text_c(ctx, "MARKIE", 0, h * 0.155, w * 0.115, ink, family="Inter Black", bold=False)
    text_c(ctx, "LAST SEEN:", 0, h * 0.215, w * 0.052, ink)
    text_c(ctx, "DEC 1 — 12:00 AM", 0, h * 0.285, w * 0.078, (0.55, 0.05, 0.06), family="Inter Black", bold=False)
    text_c(ctx, "IF SEEN, CALL 555-0133", 0, h * 0.345, w * 0.05, ink)
    # tear-off tabs
    n = 8
    tw = w / n
    top = h * 0.38
    ctx.set_line_width(max(1, w * 0.004))
    for i in range(n):
        x0 = -w / 2 + i * tw
        if i:
            ctx.set_dash([w * 0.012, w * 0.01])
            ctx.move_to(x0, top)
            ctx.line_to(x0, h / 2)
            ctx.set_source_rgba(*ink, 0.6)
            ctx.stroke()
            ctx.set_dash([])
        ctx.save()
        ctx.translate(x0 + tw * 0.62, h / 2 - h * 0.01)
        ctx.rotate(-PI / 2)
        text_l(ctx, "555-0133", 0, 0, w * 0.032, ink, family="Courier 10 Pitch")
        ctx.restore()
    ctx.restore()


# building layout (world space), with an alley gap between x=1340..1500
def _make_buildings():
    rng = np.random.default_rng(3)
    out = []
    for lo, hi in ((-2000, 1340), (1500, 3400)):
        x = lo
        while x < hi:
            w = int(rng.integers(220, 340))
            x1 = min(x + w, hi)
            top = 1300 - int(rng.integers(560, 1000))
            shade = 0.04 + rng.random() * 0.03
            wins = []
            for wy in range(top + 50, 1180, 88):
                for wx in range(x + 30, x1 - 50, 66):
                    r = rng.random()
                    lit = r < 0.11
                    col = WARM if rng.random() < 0.7 else BLUE
                    wins.append((wx, wy, 36, 52, lit, col, rng.random()))
            out.append((x, x1, top, shade, wins))
            x = x1 + int(rng.integers(0, 14))
    return out


BUILDINGS = _make_buildings()
LAMPS = [-1100, -400, 300, 1000, 1700, 2400]
GROUND = 1300


def lamp_head(x):
    return (x + 58, 760)


def draw_lamp(ctx, x, level):
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_source_rgb(0.15, 0.16, 0.19)
    ctx.set_line_width(13)
    ctx.move_to(x, GROUND)
    ctx.line_to(x, 790)
    ctx.stroke()
    ctx.set_line_width(9)
    ctx.move_to(x, 800)
    ctx.curve_to(x, 745, x + 30, 738, x + 58, 744)
    ctx.stroke()
    ctx.move_to(x + 36, 744)
    ctx.line_to(x + 80, 744)
    ctx.line_to(x + 71, 760)
    ctx.line_to(x + 45, 760)
    ctx.close_path()
    ctx.fill()
    ctx.rectangle(x - 14, GROUND - 26, 28, 26)
    ctx.fill()
    ctx.save()
    ctx.translate(x + 58, 762)
    ctx.scale(1, 0.55)
    ctx.arc(0, 0, 11, 0, 2 * PI)
    ctx.restore()
    if level > 0.05:
        ctx.set_source_rgb(1, 0.92 * level + 0.05, 0.7 * level + 0.05)
    else:
        ctx.set_source_rgb(0.18, 0.18, 0.18)
    ctx.fill()


def lamp_lights(x, level):
    if level <= 0.02:
        return []
    hx, hy = lamp_head(x)
    return [("cone", hx, hy + 6, 620, 270, 0.93 * level),
            ("pool", hx, GROUND + 5, 280, 60, 0.6 * level),
            ("pt", hx, hy, 160, level)]


def lamp_glow(ctx, x, level):
    if level <= 0.02:
        return
    hx, hy = lamp_head(x)
    glow(ctx, hx, hy, 130, WARM, 0.55 * level)
    glow(ctx, hx, hy, 40, (1, 0.95, 0.85), 0.7 * level)
    cone_haze(ctx, hx, hy + 6, 600, 260, WARM, 0.07 * level)
    glow(ctx, hx, 1560, 380, WARM, 0.12 * level, sx=0.16, sy=1.0)   # wet road reflection


def draw_street_bg(ctx, T, cam_x0, cam_x1, alley_bulb=0.0):
    for (x0, x1, top, shade, wins) in BUILDINGS:
        if x1 < cam_x0 - 50 or x0 > cam_x1 + 50:
            continue
        ctx.rectangle(x0, top, x1 - x0, GROUND - top)
        ctx.set_source_rgb(shade, shade * 1.08, shade * 1.35)
        ctx.fill()
        ctx.rectangle(x0, top, x1 - x0, 10)
        ctx.set_source_rgb(shade * 1.6, shade * 1.7, shade * 2.0)
        ctx.fill()
        ctx.set_source_rgb(shade * 0.6, shade * 0.6, shade * 0.75)
        for (wx, wy, ww, wh, lit, col, r) in wins:
            if not lit:
                ctx.rectangle(wx, wy, ww, wh)
        ctx.fill()
        for (wx, wy, ww, wh, lit, col, r) in wins:
            if lit:
                ctx.rectangle(wx, wy, ww, wh)
                ctx.set_source_rgb(*scale_col(col, 0.55 + 0.25 * r))
                ctx.fill()
    # alley
    ctx.rectangle(1340, 400, 160, GROUND - 400)
    g = cairo.LinearGradient(0, 400, 0, GROUND)
    g.add_color_stop_rgb(0, 0.015, 0.018, 0.03)
    g.add_color_stop_rgb(1, 0.03, 0.033, 0.045)
    ctx.set_source(g)
    ctx.fill()
    # fire escape lines
    ctx.set_source_rgb(0.09, 0.09, 0.11)
    ctx.set_line_width(4)
    for yy in (620, 820, 1020):
        ctx.move_to(1345, yy)
        ctx.line_to(1395, yy)
        ctx.stroke()
        ctx.move_to(1345, yy - 40)
        ctx.line_to(1395, yy - 40)
        ctx.stroke()
    # dumpster
    ctx.rectangle(1452, 1225, 46, 75)
    ctx.set_source_rgb(0.07, 0.09, 0.08)
    ctx.fill()
    # alley bulb fixture
    ctx.set_source_rgb(0.12, 0.12, 0.14)
    ctx.rectangle(1340, 925, 22, 8)
    ctx.fill()
    ctx.arc(1366, 940, 7, 0, 2 * PI)
    ctx.set_source_rgb(*(scale_col((1, 0.85, 0.6), alley_bulb) if alley_bulb > 0.05 else (0.15, 0.15, 0.15)))
    ctx.fill()
    # sidewalk + road
    ctx.rectangle(-2400, GROUND, 6000, 48)
    ctx.set_source_rgb(0.085, 0.09, 0.105)
    ctx.fill()
    ctx.rectangle(-2400, GROUND + 48, 6000, 8)
    ctx.set_source_rgb(0.13, 0.135, 0.15)
    ctx.fill()
    ctx.rectangle(-2400, GROUND + 56, 6000, 1400)
    g = cairo.LinearGradient(0, GROUND + 56, 0, 2300)
    g.add_color_stop_rgb(0, 0.035, 0.04, 0.055)
    g.add_color_stop_rgb(1, 0.015, 0.017, 0.025)
    ctx.set_source(g)
    ctx.fill()
    ctx.set_source_rgb(0.12, 0.12, 0.10)
    for i in range(-16, 30):
        ctx.rectangle(i * 160, 1640, 80, 9)
    ctx.fill()
    # bench + bus sign
    ctx.set_source_rgb(0.14, 0.14, 0.16)
    ctx.rectangle(1885, 1205, 170, 12)
    ctx.rectangle(1885, 1140, 170, 10)
    ctx.rectangle(1895, 1205, 10, 95)
    ctx.rectangle(2035, 1205, 10, 95)
    ctx.rectangle(1885, 1140, 8, 70)
    ctx.rectangle(2047, 1140, 8, 70)
    ctx.fill()
    ctx.rectangle(2086, 900, 9, 400)
    ctx.fill()
    rrect(ctx, 2056, 870, 70, 60, 8)
    ctx.set_source_rgb(0.25, 0.32, 0.45)
    ctx.fill()
    text_c(ctx, "BUS", 2091, 910, 22, (0.85, 0.9, 1.0))


def window_lights(T, cam_x0, cam_x1):
    out = []
    for (x0, x1, top, shade, wins) in BUILDINGS:
        if x1 < cam_x0 - 50 or x0 > cam_x1 + 50:
            continue
        for (wx, wy, ww, wh, lit, col, r) in wins:
            if lit:
                a = 0.6
                if r > 0.9:
                    a *= flicker(T, r * 100, 6, 0.2)
                out.append(("rect", wx, wy, ww, wh, a))
    return out


def draw_windows_glow(ctx, T, cam_x0, cam_x1):
    for (x0, x1, top, shade, wins) in BUILDINGS:
        if x1 < cam_x0 - 50 or x0 > cam_x1 + 50:
            continue
        for (wx, wy, ww, wh, lit, col, r) in wins:
            if lit:
                glow(ctx, wx + ww / 2, wy + wh / 2, 70, col, 0.05)


def ripples(ctx, T, x0, x1):
    ctx.set_line_width(1.6)
    for k in range(60):
        rx = x0 + hsh(k, 1) * (x1 - x0)
        ry = GROUND + 80 + hsh(k, 2) * 520
        ph = (T * 1.4 + hsh(k, 3)) % 1.0
        r = 4 + ph * 26
        ctx.save()
        ctx.translate(rx, ry)
        ctx.scale(1, 0.28)
        ctx.arc(0, 0, r, 0, 2 * PI)
        ctx.restore()
        ctx.set_source_rgba(0.8, 0.85, 1.0, 0.16 * (1 - ph))
        ctx.stroke()


# ----------------------------------------------------------------------------- story state (story time T)
def eli_state(T):
    walk_rate = 2 * PI * 0.62
    if T < 15.4:
        x = 100 + 150 * (T - 4)
        return dict(x=x, facing=1, walk_p=walk_rate * (T - 4), walk_amt=1.0)
    if T < 15.9:
        k = ss(15.4, 15.9, T)
        return dict(x=1810 + 12 * k, facing=1, walk_p=walk_rate * (T - 4), walk_amt=1 - k)
    if T < 16.4:
        k = (T - 15.9) / 0.5
        return dict(x=1822 - 42 * k, facing=-1, walk_p=walk_rate * (T - 15.9) * 0.8, walk_amt=0.5)
    if T >= 55.0:
        return dict(x=1830 + 22 * (T - 55), facing=-1, walk_p=-(T - 55) * 5, walk_amt=0.35)
    if T < 46.2:
        x = 1780
        if T >= 45.3:
            k = ss(45.3, 45.9, T)
            return dict(x=1780 + 50 * k, facing=-1, walk_p=-(T - 45.3) * 9, walk_amt=0.45 * (1 - k))
        return dict(x=x, facing=-1, walk_p=0, walk_amt=0)
    return dict(x=1830, facing=-1, walk_p=0, walk_amt=0)


def eli_facing(T):
    if 27.0 <= T < 29.6:
        return 1
    if 32.6 <= T < 35.5:
        return 1
    if T >= 36.7 and T < 41.2:
        return 1
    return eli_state(T)["facing"]


def eli_face(T):
    if T < 16.4:
        return dict(bt=0.15, mc=-0.15, br=-0.2)
    if T < 18.0:
        k = ss(16.4, 16.7, T)
        return dict(br=1.2 * k, mo=0.45 * k, bt=0.1)
    if 26.0 <= T < 31.0:
        if T < 27.0:
            return dict(bt=0.8, br=0.5, mw=0.5)
        if T < 28.0:
            k = ss(27.0, 27.2, T)
            return dict(br=1.3 * k, mo=0.55 * k, bt=0.4)
        return dict(bt=0.85, br=0.5, mw=0.4, look=math.sin(T * 2.5) * 0.9)
    if T < 32.6:
        return dict(bt=0.7, br=0.4, mw=0.35)
    if T < 35.5:
        return dict(br=0.6, mo=0.2, bt=0.2, mc=0)
    if T < 36.7:
        return dict(bt=0.75, br=0.4, mw=0.4)
    if T < 41.2:
        k = ss(36.7, 37.0, T)
        return dict(br=1.3 * k, mo=0.65 * k, bt=0.5 * k)
    if T < 45.0:
        return dict(bt=0.8, br=0.5, mw=0.5, look=math.sin(T * 2.2) * 0.8)
    return dict(bt=1.0, br=0.8, mw=1.0, look=-0.6)


def lamp_level(x, T):
    if x == 1700:
        if 36.0 <= T < 36.55:
            return 0.0 if T < 36.45 else flicker(T, 5, 20, 0.5) * 0.6
        if 41.0 <= T < 42.5:
            return flicker(T, 9, 14, 0.5) * (1 - 0.4 * ss(41, 42.5, T))
        if T >= 42.5:
            return 0.0
        return flicker(T, 3, 8, 0.05)
    if x == 1000:
        return flicker(T, 1, 7, 0.03)
    return 1.0


def street_cam(T):
    if T < 16.5:
        x = eli_state(T)["x"]
        return (clamp(x, -900, 1740), 960, 1.0)
    if T < 22:
        k = ss(16.5, 20.8, T)
        return (1740 + 20 * k, lerp(960, 1080, k), lerp(1.0, 1.55, k))
    if T < 41:
        d = (T - 31) * 4
        return (1850 - d, 1080, 1.3 + 0.004 * (T - 31))
    if T < 49.5:
        return (1600, 1040, 1.05 + 0.006 * (T - 41))
    if T < 55:
        k = ss(49.5, 55, T)
        return (1420, 1100, lerp(2.3, 2.55, k))
    return (1680, 1050, 1.12 + 0.02 * (T - 55))


# ----------------------------------------------------------------------------- scenes
def scene_street(ctx, T):
    cx, cy, z = street_cam(T)
    flash = lightning(T, [(9.0, 0.3), (45.0, 1.0)])
    shake = (math.sin(T * 60) * 10 * flash, math.cos(T * 53) * 8 * flash) if T > 44 else (0, 0)
    cam = (cx, cy, z, shake[0], shake[1])
    vx0, vx1 = cx - W / 2 / z, cx + W / 2 / z

    # sky
    g = cairo.LinearGradient(0, 0, 0, H)
    g.add_color_stop_rgb(0, 0.02, 0.025, 0.05)
    g.add_color_stop_rgb(0.6, 0.05, 0.06, 0.1)
    g.add_color_stop_rgb(1, 0.02, 0.02, 0.03)
    ctx.set_source(g)
    ctx.paint()

    alley_bulb = 0.0
    if T >= 45.4:
        alley_bulb = 0.55 * flicker(T, 21, 10, 0.12)

    ctx.save()
    apply_cam(ctx, *cam)
    draw_street_bg(ctx, T, vx0, vx1, alley_bulb)
    levels = {x: lamp_level(x, T) for x in LAMPS}
    for x in LAMPS:
        draw_lamp(ctx, x, levels[x])
    poster(ctx, 1700, 1050, 70, 95, -0.03)

    # characters
    post = []
    show_watcher = T >= 41.0
    if show_watcher:
        smile = watcher_smile(T)
        arms = [(0.1, 0.12), (0.12, 0.15)]
        wx, wfacing, wwalk, wp = 1420, 0, 0.0, 0.0
        if 51.6 <= T < 55:
            curl = (math.sin((T - 51.6) * 5.5) + 1) / 2
            arms = [(0.1, 0.12), (1.45, lerp(1.0, 2.7, curl))]
        if T >= 55:   # steps out of the alley toward Eli
            wx = 1420 + 60 * (T - 55)
            wfacing, wwalk, wp, arms = 0, 0.45, (T - 55) * 3.6, None
        wcol = (0.42, 0.42, 0.46) if T < 45 else (0.6, 0.6, 0.64)
        info = stick(ctx, wx, GROUND - 6, s=0.98, facing=wfacing, arms=arms, walk_amt=wwalk, walk_p=wp,
                     acc=("fedora", "coat"), face=dict(nomouth=True), color=wcol, T=T, lw=6.5)
        hx, hy = info["head"]
        HR = info["HR"]
        mouth = watcher_mouth(hx, hy, HR, smile)
        post.append(("watcher", hx, hy, HR, smile, mouth))

    if 31.0 <= T < 36.25:
        talk = (32.2 <= T < 32.8) or (33.3 <= T < 35.2)
        sf = dict(mc=0.35, br=0.15, mo=(0.25 + 0.25 * abs(math.sin(T * 13))) if talk else 0.0)
        stick(ctx, 1965, GROUND, s=1.0, facing=-1, hip_y=1198,
              legs=[(1.35, -0.12), (1.45, -0.05)], arms=[(0.45, 1.35), (0.55, 1.45)],
              acc=("beanie", "glasses"), face=sf, T=T)

    es = eli_state(T)
    info = stick(ctx, es["x"], GROUND, s=1.0, facing=eli_facing(T), walk_p=es["walk_p"],
                 walk_amt=es["walk_amt"], face=eli_face(T), acc=("scarf",), T=T)
    ctx.restore()

    # lighting
    lights = []
    for x in LAMPS:
        lights += lamp_lights(x, levels[x])
    lights.append(("pt", 2091, 900, 330, 0.55))       # bus sign
    lights += window_lights(T, vx0, vx1)
    if alley_bulb > 0:
        lights.append(("pt", 1366, 945, 330, alley_bulb))
    if show_watcher:
        lights.append(("pt", mouth[5][0], mouth[5][1], 70, 0.6 * ember(T)))
    dark = 0.80
    if T >= 42.5:
        dark = 0.86
    if 36.0 <= T < 36.45:
        dark = 0.94
    dark *= (1 - 0.75 * flash)
    darkness(ctx, dark, lights, cam)

    ctx.save()
    apply_cam(ctx, *cam)
    draw_windows_glow(ctx, T, vx0, vx1)
    for x in LAMPS:
        lamp_glow(ctx, x, levels[x])
    glow(ctx, 2091, 900, 120, BLUE, 0.15)
    if alley_bulb > 0:
        glow(ctx, 1366, 940, 90, WARM, 0.5 * alley_bulb)
    ripples(ctx, T, vx0, vx1)
    for p in post:
        if p[0] == "watcher":
            _, hx, hy, HR, smile, (left, c1, c2, right, cig0, cig1) = p
            vis = 0.12 + 0.68 * ss(45.0, 45.3, T)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            # one mouth: dim flat line that curls into a bright grin
            col = lerp(0.6, 1.0, smile)
            ctx.move_to(*left)
            ctx.curve_to(*c1, *c2, *right)
            ctx.set_line_width(HR * lerp(0.09, 0.13, smile))
            ctx.set_source_rgba(col, col, col, max(vis, smile))
            ctx.stroke()
            if smile > 0:
                glow(ctx, hx, hy + HR * 0.5, HR * 1.0, (1, 1, 1), 0.12 * smile)
            # cigarette held in the mouth corner
            ctx.move_to(*cig0)
            ctx.line_to(*cig1)
            ctx.set_line_width(HR * 0.09)
            ctx.set_source_rgba(0.85, 0.85, 0.85, max(vis, 0.5 * ember(T)))
            ctx.stroke()
            e = ember(T)
            glow(ctx, cig1[0], cig1[1], 26, (1.0, 0.45, 0.1), 0.9 * e)
            glow(ctx, cig1[0], cig1[1], 6, (1.0, 0.8, 0.5), 1.0 * e)
    ctx.restore()

    rain(ctx, T)
    finish(ctx, T, flash)



def watcher_mouth(hx, hy, HR, smile):
    """Returns mouth curve points and cigarette (start, end); everything moves with the smile."""
    mx, my = hx, hy + HR * 0.42
    wd = HR * lerp(0.30, 0.74, smile)
    lift = HR * 0.13 * smile
    sag = HR * 0.30 * smile
    left = (mx - wd, my - lift)
    right = (mx + wd, my - lift)
    c1 = (mx - wd * 0.4, my + sag)
    c2 = (mx + wd * 0.4, my + sag)
    a = -0.12 - 0.5 * smile               # cigarette tilts up as the grin widens
    L = HR * 0.55
    cig0 = (right[0] - HR * 0.06, right[1])
    cig1 = (cig0[0] + math.cos(a) * L, cig0[1] + math.sin(a) * L)
    return left, c1, c2, right, cig0, cig1


def watcher_smile(T):
    if T >= 55:
        return 1.0
    return ss(50.5, 51.8, T) if T >= 50.5 else 0.0


def ember(T):
    if T < 43.5:
        return 0.0
    base = ss(43.5, 44.2, T)
    return base * (0.55 + 0.45 * (0.5 + 0.5 * math.sin(T * 1.7)))


def poster_closeup(ctx, T, cam, flick=1.0, flash=0.0, figure=0.07):
    # background: wet wall w/ bokeh
    g = cairo.LinearGradient(0, 0, 0, H)
    g.add_color_stop_rgb(0, 0.03, 0.035, 0.05)
    g.add_color_stop_rgb(1, 0.01, 0.01, 0.02)
    ctx.set_source(g)
    ctx.paint()
    for i in range(9):
        bx, by = hsh(i, 11) * W, hsh(i, 12) * H
        glow(ctx, bx, by, 60 + 90 * hsh(i, 13), WARM if i % 3 else BLUE, 0.06)
    ctx.save()
    apply_cam(ctx, *cam)
    ctx.rectangle(470, -400, 140, 2800)
    g = cairo.LinearGradient(470, 0, 610, 0)
    g.add_color_stop_rgb(0, 0.08, 0.085, 0.1)
    g.add_color_stop_rgb(0.5, 0.18, 0.19, 0.22)
    g.add_color_stop_rgb(1, 0.06, 0.065, 0.08)
    ctx.set_source(g)
    ctx.fill()
    poster(ctx, 540, 930, 660, 890, -0.025, figure=figure)
    ctx.restore()
    dark = 0.62 * (1 - 0.7 * flash)
    lights = [("cone", 540, -250, 1700, 900, 0.9 * flick), ("pt", 540, 800, 700, 0.5 * flick)]
    darkness(ctx, dark, lights, cam)
    ctx.save()
    apply_cam(ctx, *cam)
    cone_haze(ctx, 540, -250, 1500, 800, WARM, 0.05 * flick)
    ctx.restore()


def scene_hook(ctx, Tg):
    """Global 0..5: WHAT IF hook over the poster, then the title stamp."""
    flick = 1.0
    if 1.15 <= Tg < 1.5:
        flick = flicker(Tg, 2, 25, 0.6)
    flash = lightning(Tg, [(2.6, 1.0)])
    z = 1.0 + 0.08 * (Tg / HOOK)
    sx = math.sin(Tg * 50) * 8 * flash
    poster_closeup(ctx, Tg, (540, 840, z, sx, 0), flick, flash)
    rain(ctx, Tg + 30)
    finish(ctx, Tg, flash)
    # dim the poster area slightly under the top title for legibility
    a_what = ss(0.15, 0.4, Tg) * (1 - ss(4.0, 4.25, Tg))
    if a_what > 0:
        g = cairo.LinearGradient(0, 250, 0, 700)
        g.add_color_stop_rgba(0, 0, 0, 0, 0.75 * a_what)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(g)
        ctx.rectangle(0, 250, W, 450)
        ctx.fill()
        n = int(clamp((Tg - 0.15) * 14, 0, 10))
        s = "WHAT IF..."[:n]
        font(ctx, 140, "Inter Black", False)
        full = ctx.text_extents("WHAT IF...").x_advance
        text_l(ctx, s, W / 2 - full / 2, 455, 140, (1, 1, 1), a_what, family="Inter Black", bold=False)
    # title stamp
    if Tg >= 4.2:
        k = ss(4.2, 4.35, Tg)
        sc = lerp(1.6, 1.0, k)
        a = k * (1 - ss(4.75, 5.0, Tg))
        ctx.save()
        ctx.set_source_rgba(0, 0, 0, 0.55 * a)
        ctx.paint()
        ctx.translate(W / 2, 900)
        ctx.rotate(-0.06)
        ctx.scale(sc, sc)
        rrect(ctx, -400, -150, 800, 240, 18)
        ctx.set_line_width(12)
        ctx.set_source_rgba(*RED, a)
        ctx.stroke()
        text_c(ctx, "MISSING", 0, 22, 170, RED, a, family="Inter Black", bold=False)
        text_c(ctx, "PART 1", 0, 72, 44, (1, 1, 1), a, spacing=10)
        ctx.restore()


def scene_poster_insert(ctx, T):
    t = T - 21
    if t < 1.0:
        cam = (540, 960, 1.0 + 0.05 * t)
    elif t < 2.9:
        k = ss(1.0, 2.0, t)
        cam = (540, lerp(960, 1040, k), lerp(1.05, 1.75, k))
    else:
        k = ss(2.9, 3.6, t)
        cam = (540, lerp(1040, 1160, k), lerp(1.75, 1.95, k) + 0.02 * (t - 2.9))
    poster_closeup(ctx, T, cam, flicker(T, 4, 8, 0.05))
    rain(ctx, T)
    finish(ctx, T)


def bokeh_bg(ctx, T, tint=WARM, dim=1.0):
    g = cairo.LinearGradient(0, 0, 0, H)
    g.add_color_stop_rgb(0, 0.03, 0.035, 0.06)
    g.add_color_stop_rgb(1, 0.01, 0.01, 0.02)
    ctx.set_source(g)
    ctx.paint()
    for i in range(12):
        bx = hsh(i, 21) * W + math.sin(T * 0.3 + i) * 10
        by = hsh(i, 22) * H * 0.75
        col = tint if i % 3 else (0.6, 0.3, 0.3)
        glow(ctx, bx, by, 50 + 120 * hsh(i, 23), col, 0.10 * dim)


def scene_eli_close(ctx, T):
    """Story 26..31: Eli close-up, worried."""
    bokeh_bg(ctx, T)
    z = 1.0 + 0.1 * ss(26, 31, T)
    cam = (540, 900, z)
    look = [-0.9, 0.9, 0.0, -0.6][int((T - 26) * 1.3) % 4]
    ctx.save()
    apply_cam(ctx, *cam)
    stick(ctx, 540, 1950, s=3.6, facing=0, face=dict(bt=0.85, br=0.45, mw=0.45, look=look),
          acc=("scarf",), T=T, lw=5.5, arms=[(0.12, 0.12), (0.12, 0.12)])
    ctx.restore()
    darkness(ctx, 0.78, [("pt", 760, 380, 1500, 0.8), ("pt", 540, 800, 600, 0.3)], cam)
    ctx.save()
    apply_cam(ctx, *cam)
    glow(ctx, 900, 200, 500, WARM, 0.12)
    ctx.restore()
    rain(ctx, T)
    finish(ctx, T)


def draw_phone_body(ctx, pw, ph):
    glow(ctx, 0, 0, 800, BLUE, 0.2)
    rrect(ctx, -pw / 2 - 16, -ph / 2 - 16, pw + 32, ph + 32, 70)
    ctx.set_source_rgb(0.05, 0.05, 0.06)
    ctx.fill()
    rrect(ctx, -pw / 2, -ph / 2, pw, ph, 56)
    g = cairo.LinearGradient(0, -ph / 2, 0, ph / 2)
    g.add_color_stop_rgb(0, 0.06, 0.09, 0.2)
    g.add_color_stop_rgb(1, 0.16, 0.08, 0.22)
    ctx.set_source(g)
    ctx.fill()


def draw_phone_hand(ctx, pw):
    ctx.set_source_rgb(0.75, 0.75, 0.78)
    ctx.set_line_width(26)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.move_to(-pw / 2 - 10, 250)
    ctx.line_to(-pw / 2 - 40, 700)
    ctx.stroke()
    ctx.move_to(-pw / 2 - 20, 260)
    ctx.line_to(-pw / 2 + 40, 160)
    ctx.stroke()
    for fy in (150, 260, 370):
        ctx.move_to(pw / 2 + 10, fy)
        ctx.line_to(pw / 2 - 30, fy + 30)
        ctx.stroke()


def notif(ctx, pw, ny, title, sub, a=1.0):
    rrect(ctx, -pw / 2 + 28, ny, pw - 56, 150, 30)
    ctx.set_source_rgba(0.92, 0.92, 0.96, 0.92 * a)
    ctx.fill()
    ctx.arc(-pw / 2 + 90, ny + 75, 32, 0, 2 * PI)
    ctx.set_source_rgba(*RED, a)
    ctx.fill()
    ctx.set_source_rgba(1, 1, 1, a)
    ctx.set_line_width(7)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.arc(-pw / 2 + 90, ny + 75, 15, PI * 0.75, PI * 1.75)
    ctx.stroke()
    text_l(ctx, title, -pw / 2 + 140, ny + 65, 34, (0.1, 0.1, 0.12), a)
    text_l(ctx, sub, -pw / 2 + 140, ny + 110, 30, (0.75, 0.08, 0.1), a, family="Inter")


def scene_ring(ctx, g):
    """Global 73..83: the poster's number calls; then missed call + voicemail."""
    t = g - 73.0
    ringing = 0.4 <= t < 6.0
    bokeh_bg(ctx, g, BLUE, 0.6)
    cx, cy = 540, 900
    z = 1.0 + 0.02 * t
    buzz = math.sin(g * 120) * 6 if ringing and (t * 1.6) % 1.0 < 0.55 else 0.0
    pw, ph = 560, 1060
    ctx.save()
    ctx.translate(cx + buzz, cy)
    ctx.scale(z, z)
    ctx.rotate(-0.04)
    draw_phone_body(ctx, pw, ph)
    if t < 6.0:
        text_c(ctx, "Incoming call", 0, -360, 36, (0.8, 0.84, 1.0), family="Inter")
        text_c(ctx, "555-0133", 0, -260, 96, (1, 1, 1), family="Inter Display Light", bold=False)
        text_c(ctx, "11:58 PM", 0, -195, 32, (0.7, 0.72, 0.85), family="Inter")
        for k in range(3):
            ph_ = ((t * 0.9) + k / 3) % 1.0
            ctx.arc(0, -10, 80 + 120 * ph_, 0, 2 * PI)
            ctx.set_line_width(4)
            ctx.set_source_rgba(1, 1, 1, 0.3 * (1 - ph_) * (1 if ringing else 0))
            ctx.stroke()
        ctx.arc(0, -10, 80, 0, 2 * PI)
        ctx.set_source_rgb(0.25, 0.27, 0.35)
        ctx.fill()
        text_c(ctx, "?", 0, 22, 90, (0.85, 0.88, 1.0), family="Inter Black", bold=False)
        pul = 1.0 + 0.08 * math.sin(t * 8) * (1 if ringing else 0)
        for bx, col in ((-140, (0.85, 0.2, 0.2)), (140, (0.2, 0.75, 0.35))):
            ctx.arc(bx, 330, 62 * pul, 0, 2 * PI)
            ctx.set_source_rgb(*col)
            ctx.fill()
        text_c(ctx, "Decline", -140, 430, 28, (0.85, 0.85, 0.9), family="Inter")
        text_c(ctx, "Accept", 140, 430, 28, (0.85, 0.85, 0.9), family="Inter")
    else:
        text_c(ctx, "Monday, November 30", 0, -300, 38, (0.85, 0.88, 1.0), family="Inter")
        text_c(ctx, "11:58", 0, -120, 200, (1, 1, 1), family="Inter Display Light", bold=False)
        k1 = ss(6.1, 6.45, t)
        notif(ctx, pw, lerp(-ph / 2 - 160, 20, k1), "Missed call", "555-0133")
        if t >= 7.5:
            k2 = ss(7.5, 7.85, t)
            notif(ctx, pw, lerp(-ph / 2 - 160, 190, k2), "New voicemail", "555-0133  ·  0:09")
    for i in range(14):
        dx = (hsh(i, 31) - 0.5) * pw * 0.9
        dy = (hsh(i, 32) - 0.5) * ph * 0.9
        r = 6 + 12 * hsh(i, 33)
        ctx.arc(dx, dy, r, 0, 2 * PI)
        ctx.set_source_rgba(0.7, 0.8, 1.0, 0.12)
        ctx.fill()
    draw_phone_hand(ctx, pw)
    ctx.restore()
    darkness(ctx, 0.45, [("pt", cx, cy, 900, 0.9)])
    rain(ctx, g, 0.6)
    finish(ctx, g, vig=0.85)


def scene_voicemail(ctx, g):
    """Global 83..93: Eli listens to the voicemail. It's his own voice."""
    t = g - 83.0
    bokeh_bg(ctx, g, BLUE, 0.5)
    z = 1.0 + 0.14 * ss(0, 10, t)
    cam = (540, 880, z)
    if g < 90.8:
        face = dict(bt=0.85, br=0.35, mw=0.3, look=-0.35)
    else:
        k = ss(90.8, 91.1, g)
        face = dict(br=1.3 * k, mo=0.6 * k, bt=0.6, look=-0.35 * (1 - k))
    ctx.save()
    apply_cam(ctx, *cam)
    info = stick(ctx, 540, 1950, s=3.6, facing=0, face=face, acc=("scarf",), T=g, lw=5.5,
                 arms=[(0.12, 0.12), (1.9, 3.5)])
    hxp, hyp = info["hands"][1]
    ctx.save()
    ctx.translate(hxp - 10, hyp + 20)
    ctx.rotate(-0.25)
    rrect(ctx, -45, -95, 90, 190, 16)
    ctx.set_source_rgb(0.05, 0.05, 0.06)
    ctx.fill()
    rrect(ctx, -45, -95, 90, 190, 16)
    ctx.set_line_width(4)
    ctx.set_source_rgb(0.4, 0.55, 0.9)
    ctx.stroke()
    ctx.restore()
    ctx.restore()
    darkness(ctx, 0.88, [("pt", hxp - 60, hyp + 30, 850, 0.92), ("pt", 900, 200, 900, 0.3)], cam)
    ctx.save()
    apply_cam(ctx, *cam)
    glow(ctx, hxp - 30, hyp + 20, 420, BLUE, 0.2)
    ctx.restore()
    # voicemail waveform widget
    if g < 90.6:
        a = ss(83.0, 83.4, g) * (1 - ss(90.2, 90.6, g))
        rrect(ctx, 290, 370, 500, 86, 43)
        ctx.set_source_rgba(0, 0, 0, 0.55 * a)
        ctx.fill()
        ctx.arc(340, 413, 22, 0, 2 * PI)
        ctx.set_source_rgba(*RED, a)
        ctx.fill()
        for i in range(30):
            amp = (0.25 + 0.75 * abs(math.sin(g * 7 + i * 0.9) * math.sin(g * 3.1 + i * 0.37)))
            hgt = 8 + 30 * amp
            ctx.rectangle(385 + i * 12, 413 - hgt / 2, 6, hgt)
        ctx.set_source_rgba(1, 1, 1, 0.85 * a)
        ctx.fill()
        text_l(ctx, "0:0%d" % min(9, int(t)), 755 - 20, 422, 24, (1, 1, 1), 0.7 * a, family="Inter")
    rain(ctx, g, 0.5, 0.6)
    finish(ctx, g, vig=0.9)


def scene_photo(ctx, g):
    """Global 30..38: push into the poster photo; a figure is standing behind Eli."""
    t = g - 30.0
    py = 930 - 0.10 * 890
    k1 = ss(0, 2.6, t)
    k2 = ss(5.4, 7.2, t)
    z = lerp(1.7, 2.9, k1) + 0.7 * k2
    cx = lerp(540, 540 + 0.62 * 660 * 0.31 * 0.75, k2)
    flash = lightning(g, [(35.85, 0.9)])
    fig = 0.07 + 0.75 * ss(35.8, 36.2, g)
    poster_closeup(ctx, g, (cx, py + 10, z, math.sin(g * 50) * 6 * flash, 0), flicker(g, 7, 8, 0.05), flash,
                   figure=fig)
    rain(ctx, g)
    finish(ctx, g, flash)


def countdown(ctx, g):
    """'MIDNIGHT IN mm:ss' suspense clock (in-story time runs faster than real time)."""
    keys = [(46.2, 780), (49, 768), (59, 655), (73, 150), (83, 118), (93, 74), (98, 60), (103.4, 52)]
    if g < keys[0][0] or g >= 103.4 or 73 <= g < 93:
        return
    ts, vs = zip(*keys)
    rem = int(np.interp(g, ts, vs))
    a = ss(46.2, 46.6, g)
    urgent = rem <= 120
    col = RED if urgent or (int(g * 2) % 2 == 0 and g < 47.5) else (1, 1, 1)
    pul = 1.0 + (0.06 * math.exp(-((g * 1.0) % 1.0) * 6) if urgent else 0.0)
    ctx.save()
    ctx.translate(W / 2, 392)
    ctx.scale(pul, pul)
    rrect(ctx, -200, -36, 400, 62, 31)
    ctx.set_source_rgba(0, 0, 0, 0.55 * a)
    ctx.fill()
    ctx.arc(-162, -5, 14, 0, 2 * PI)
    ctx.set_line_width(4)
    ctx.set_source_rgba(*col, a)
    ctx.stroke()
    ctx.move_to(-162, -5)
    ctx.line_to(-162, -15)
    ctx.move_to(-162, -5)
    ctx.line_to(-154, -5)
    ctx.stroke()
    text_l(ctx, "MIDNIGHT IN", -134, 4, 24, (0.85, 0.85, 0.9), 0.9 * a, family="Inter")
    font(ctx, 38, "DejaVu Sans Mono")
    digits = "%02d:%02d" % (rem // 60, rem % 60)
    dw = ctx.text_extents(digits).x_advance
    text_l(ctx, digits, 178 - dw, 10, 38, col, a, family="DejaVu Sans Mono")
    ctx.restore()



def scene_eli_phone(ctx, T):
    """Story 58.8..64.2: terrified face lit from below by the phone."""
    t = T - 58.8
    bpm = lerp(85, 140, clamp(t / 5.2))
    beat = (t * bpm / 60) % 1.0
    pulse = math.exp(-beat * 10) * 0.018
    g = cairo.LinearGradient(0, 0, 0, H)
    g.add_color_stop_rgb(0, 0.01, 0.012, 0.02)
    g.add_color_stop_rgb(1, 0.02, 0.025, 0.05)
    ctx.set_source(g)
    ctx.paint()
    z = 1.05 + 0.14 * ss(0, 5.4, t) + pulse
    cam = (540, 920, z)
    ctx.save()
    apply_cam(ctx, *cam)
    info = stick(ctx, 540, 2000, s=3.6, facing=0,
                 face=dict(bt=1.0, br=0.9, mw=1.0, look=math.sin(t * 25) * 0.08),
                 acc=("scarf",), T=T, lw=5.5, arms=[(0.35, -1.35), (0.35, -1.35)])
    (h0, h1) = info["hands"]
    px, py = (h0[0] + h1[0]) / 2, (h0[1] + h1[1]) / 2
    rrect(ctx, px - 85, py - 150, 170, 300, 22)
    ctx.set_source_rgb(0.04, 0.04, 0.05)
    ctx.fill()
    ctx.restore()
    darkness(ctx, 0.93, [("pt", px, py - 120, 900, 0.95)], cam)
    ctx.save()
    apply_cam(ctx, *cam)
    glow(ctx, px, py - 100, 700, BLUE, 0.22)
    glow(ctx, px, py - 150, 140, (0.7, 0.85, 1.0), 0.5)
    ctx.restore()
    rain(ctx, T, 0.5, 0.6)
    finish(ctx, T, vig=0.9)
    if T >= 64.2:
        ctx.set_source_rgb(0, 0, 0)
        ctx.paint()


def scene_choice(ctx, T):
    t = T - 64.4
    ctx.set_source_rgb(0.02, 0.02, 0.03)
    ctx.paint()
    ctx.save()
    ctx.push_group()
    poster(ctx, 540, 960, 900, 1210, 0.04)
    ctx.pop_group_to_source()
    ctx.paint_with_alpha(0.05)
    ctx.restore()
    rain(ctx, T, 0.5, 0.6)
    fade = ss(0.0, 0.5, t)

    text_c(ctx, "WHAT SHOULD MARKIE DO?", W / 2, 400, 68, (1, 1, 1), fade, family="Inter Black", bold=False)
    text_c(ctx, "11:59 PM — one minute left", W / 2, 462, 38, RED, fade, family="Inter")

    def panel(y0, letter, l1, l2, sub, accent, delay, side, idx):
        k = ss(0.3 + delay, 0.85 + delay, t)
        if k <= 0:
            return
        off = (1 - k) * 700 * side
        active = (int(t * 1.2) % 2) == idx
        pul = 0.5 + 0.5 * math.sin(t * 6) if active else 0.0
        ctx.save()
        ctx.translate(off, 0)
        rrect(ctx, 80, y0, 920, 370, 32)
        ctx.set_source_rgba(0.07, 0.07, 0.09, 0.95 * k)
        ctx.fill_preserve()
        ctx.set_line_width(5 + 3 * pul)
        ctx.set_source_rgba(*accent, (0.6 + 0.4 * pul) * k)
        ctx.stroke()
        bs = 1.0 + 0.08 * pul
        ctx.save()
        ctx.translate(195, y0 + 185)
        ctx.scale(bs, bs)
        ctx.arc(0, 0, 72, 0, 2 * PI)
        ctx.set_source_rgba(*accent, k)
        ctx.fill()
        text_c(ctx, letter, 0, 30, 88, (1, 1, 1), k, family="Inter Black", bold=False)
        ctx.restore()
        text_l(ctx, l1, 300, y0 + 150, 60, (1, 1, 1), k, family="Inter Black", bold=False)
        text_l(ctx, l2, 300, y0 + 220, 60, (1, 1, 1), k, family="Inter Black", bold=False)
        text_l(ctx, sub, 302, y0 + 284, 36, (0.7, 0.7, 0.75), k, family="Inter")
        ctx.restore()
        return off

    offa = panel(530, "A", "FOLLOW THE", "FIGURE", "into the alley", RED, 0.0, -1, 0)
    offb = panel(950, "B", "CALL BACK", "THE VOICE", "...it sounds like you", TEAL, 0.25, 1, 1)
    # icons
    if offa is not None:
        ctx.save()
        ctx.translate(offa, 0)
        stick(ctx, 900, 870, s=0.62, facing=0, acc=("fedora", "coat"), face=dict(mc=0.6),
              color=(0.75, 0.75, 0.8), arms=[(0.1, 0.1), (1.45, 2.2 + 0.4 * math.sin(t * 5))], T=T, lw=7)
        ctx.restore()
    if offb is not None:
        ctx.save()
        ctx.translate(offb + 905, 1135)
        ctx.rotate(0.12 + math.sin(t * 30) * 0.03 * (int(t * 1.2) % 2))
        rrect(ctx, -55, -100, 110, 200, 18)
        ctx.set_source_rgb(0.85, 0.85, 0.9)
        ctx.set_line_width(7)
        ctx.stroke()
        rrect(ctx, -40, -80, 80, 150, 8)
        ctx.set_source_rgba(*TEAL, 0.6)
        ctx.fill()
        ctx.restore()

    k = ss(1.0, 1.5, t)
    font(ctx, 66, "Inter Black", False)
    parts = [("COMMENT ", (1, 1, 1)), ("A", RED), (" or ", (1, 1, 1)), ("B", TEAL)]
    total = sum(ctx.text_extents(p).x_advance for p, _ in parts)
    x = W / 2 - total / 2
    for p, col in parts:
        ctx.move_to(x, 1460)
        ctx.set_source_rgba(*col, k)
        ctx.show_text(p)
        x += ctx.text_extents(p).x_advance
    text_c(ctx, "Most-liked comment decides Part 2", W / 2, 1522, 36, (0.8, 0.8, 0.85), k, family="Inter")
    by = 1565 + abs(math.sin(t * 4)) * 14
    ctx.move_to(W / 2 - 22, by)
    ctx.line_to(W / 2 + 22, by)
    ctx.line_to(W / 2, by + 24)
    ctx.close_path()
    ctx.set_source_rgba(1, 1, 1, 0.8 * k)
    ctx.fill()
    finish(ctx, T, vig=0.6)


# ----------------------------------------------------------------------------- frame dispatch
def draw(ctx, Tg):
    draw_scene(ctx, Tg)
    for text, t0, t1, o in CAPTIONS:
        caption(ctx, text, t0, t1, Tg, **o)


# global timeline: (start, end, scene, story-time offset)  story T = global + offset
TIMELINE = [
    (0.0, 5.0, "hook", 0.0),
    (5.0, 25.0, "street", -4.0),       # walk + intro + discovery (story 1..21)
    (25.0, 30.0, "poster", -4.0),      # poster insert (story 21..26)
    (30.0, 38.0, "photo", 0.0),        # the photo clue
    (38.0, 43.0, "street", -12.0),     # Eli spins around (story 26..31)
    (43.0, 49.0, "eliclose", -17.0),   # 13 minutes (story 26..32)
    (49.0, 73.0, "street", -18.0),     # stranger, streetlight dies, the watcher (story 31..55)
    (73.0, 83.0, "ring", 0.0),         # the poster's number calls
    (83.0, 93.0, "voicemail", 0.0),    # his own voice
    (93.0, 98.0, "street", -38.0),     # the watcher steps out (story 55..60)
    (98.0, 103.6, "eliphone", -39.2),  # one minute (story 58.8..64.4)
    (103.6, 999, "choice", -39.2),
]


def draw_scene(ctx, Tg):
    for t0, t1, name, off in TIMELINE:
        if t0 <= Tg < t1:
            T = Tg + off
            {"hook": lambda: scene_hook(ctx, Tg),
             "street": lambda: scene_street(ctx, T),
             "poster": lambda: scene_poster_insert(ctx, T),
             "photo": lambda: scene_photo(ctx, Tg),
             "eliclose": lambda: scene_eli_close(ctx, T),
             "ring": lambda: scene_ring(ctx, Tg),
             "voicemail": lambda: scene_voicemail(ctx, Tg),
             "eliphone": lambda: scene_eli_phone(ctx, T),
             "choice": lambda: scene_choice(ctx, T)}[name]()
            break
    if HOOK + 0.6 <= Tg < 103.4:
        series_label(ctx, 0.85 * ss(HOOK + 0.6, HOOK + 1.2, Tg))
    countdown(ctx, Tg)


def render_frame(i):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    draw(ctx, i / FPS)
    surf.flush()
    return bytes(surf.get_data())


def stills(times):
    os.makedirs("stills", exist_ok=True)
    for t in times:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        ctx = cairo.Context(surf)
        draw(ctx, t)
        surf.write_to_png(f"stills/t{t:06.2f}.png")
        print("wrote", t)


def main():
    if "--stills" in sys.argv:
        ts = [float(a) for a in sys.argv[sys.argv.index("--stills") + 1:]]
        stills(ts or [1.0, 3.0, 4.3, 8, 15, 18, 23.5, 25.5, 29, 34, 38, 44, 46.5, 49, 53.5, 55.5, 58.6, 61, 66, 70])
        return
    out = "missing_part1.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if os.path.exists("audio.wav"):
        cmd += ["-i", "audio.wav", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-shortest", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with Pool(os.cpu_count()) as pool:
        for i, buf in enumerate(pool.imap(render_frame, range(N), chunksize=4)):
            p.stdin.write(buf)
            if i % 150 == 0:
                print(f"frame {i}/{N}", flush=True)
    p.stdin.close()
    p.wait()
    print("done ->", out)


if __name__ == "__main__":
    main()
