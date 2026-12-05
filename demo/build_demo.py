#!/usr/bin/env python3
"""Build the Five-Minute Forecast demo video (1280x720, 30 fps, ~2:05).

Assembles REAL frames captured from the running app (local server,
ROUND_SECONDS=20 so full rounds play out in seconds) with PIL caption
bands and title/closing cards, then encodes with ffmpeg. Silent.

Frame sources (captured 2026-12-05, scratch server in /tmp/fmf):
  frames/1_cold_open       wide 1280x720, four live pool cards
  frames/reshoot_r1        narrow 1520x1440 hero round: camera bets
                           50 DOWN on ZEC/SOL round #89824182 and wins
                           (payout 106 from a 425 pool)
  frames/reshoot_winafter  wide, leaderboard + settlement history
  frames/5_signal          wide, Scout signal rules expanded
  frames/6_board_faucet    wide, leaderboard, faucet claim 100 -> 1,100,
                           then a fresh 25 UP bet (balance 1,075)
"""
import hashlib
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 30
SRC = "/tmp/fmf/frames"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
SEQ = "/tmp/fmf/video_seq"
UNIQUE = "/tmp/fmf/video_unique"
os.makedirs(SEQ, exist_ok=True)
os.makedirs(UNIQUE, exist_ok=True)

BG = (11, 15, 23)
TEXT = (230, 237, 243)
MUTED = (147, 161, 176)
FAINT = (92, 107, 122)
GREEN = (47, 214, 138)
AMBER = (255, 200, 87)
RED = (255, 92, 108)
WHITE = (245, 248, 250)

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def load_frame(beat, idx):
    p = os.path.join(SRC, beat, f"f{idx:04d}.png")
    return Image.open(p).convert("RGB")


def fit(img):
    """Fit a captured frame onto the 1280x720 canvas (pillarbox if
    portrait-ish), centered on the app background colour."""
    canvas = Image.new("RGB", (W, H), BG)
    scale = min(W / img.width, H / img.height)
    nw, nh = round(img.width * scale), round(img.height * scale)
    r = img.resize((nw, nh), Image.LANCZOS)
    canvas.paste(r, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def caption(img, text):
    """Bottom caption band with centered white bold text."""
    band = Image.new("RGB", (W, 64), (5, 8, 14))
    img.paste(band, (0, H - 64))
    d = ImageDraw.Draw(img)
    f = font(SANS_B, 27)
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, H - 64 + 17), text, font=f, fill=WHITE)
    return img


def blend_to_bg(img, a):
    if a >= 0.999:
        return img
    return Image.blend(Image.new("RGB", (W, H), BG), img, a)


def fade_alpha(i, n, k=8):
    if i < k:
        return (i + 1) / k
    if i >= n - k:
        return max(0.0, (n - i) / k)
    return 1.0


def appear(i, start, dur=12):
    if i < start:
        return 0.0
    return min(1.0, (i - start + 1) / dur)


def blend_color(c, a):
    return tuple(round(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


def centered(d, cx, y, text, fnt, fill):
    w = d.textlength(text, font=fnt)
    d.text((cx - w / 2, y), text, font=fnt, fill=fill)


# ------------------------------------------------------------------ cards

def title_card(i, n):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    a1, a2, a3 = appear(i, 4), appear(i, 18), appear(i, 34)
    if a1 > 0:
        bw = 90 * a1
        d.rectangle([W / 2 - bw / 2, 218, W / 2 + bw / 2, 224],
                    fill=blend_color(AMBER, a1))
        # "Five-Minute" white + "Forecast" amber, centered as one line
        f = font(SANS_B, 84)
        t1, t2 = "Five-Minute ", "Forecast"
        w1 = d.textlength(t1, font=f)
        w2 = d.textlength(t2, font=f)
        x = (W - w1 - w2) / 2
        d.text((x, 252), t1, font=f, fill=blend_color(WHITE, a1))
        d.text((x + w1, 252), t2, font=f, fill=blend_color(AMBER, a1))
    if a2 > 0:
        centered(d, W / 2, 392,
                 "A live 5-minute UP/DOWN prediction terminal",
                 font(SANS, 34), blend_color(TEXT, a2))
        centered(d, W / 2, 442, "for real Solana DEX pools",
                 font(SANS, 34), blend_color(TEXT, a2))
    if a3 > 0:
        centered(d, W / 2, 560,
                 "Solana Perps & Prediction Markets Hackathon",
                 font(MONO, 24), blend_color(GREEN, a3))
    return blend_to_bg(img, fade_alpha(i, n))


def closing_card(i, n):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    a1, a2, a3 = appear(i, 6), appear(i, 30), appear(i, 60)
    if a1 > 0:
        centered(d, W / 2, 238, "No wallet. No signing. No real money.",
                 font(SANS_B, 52), blend_color(WHITE, a1))
    if a2 > 0:
        centered(d, W / 2, 330,
                 "Just the market loop, live on Solana data.",
                 font(SANS, 36), blend_color(MUTED, a2))
    if a3 > 0:
        centered(d, W / 2, 470, "github.com/0xidan/solana-5m-predict",
                 font(MONO_B, 36), blend_color(GREEN, a3))
        centered(d, W / 2, 528, "Five-Minute Forecast - play credits only",
                 font(MONO, 24), blend_color(FAINT, a3))
    return blend_to_bg(img, fade_alpha(i, n, k=10))


# ----------------------------------------------------------------- scenes
# Each scene: list of (image, hold_frames) expanded at 30 fps.

def seg(beat, first, last, hold, cap=None, cap_from=None):
    """Frames first..last of a beat, each held `hold` output frames.
    cap_from: (frame_index, text) - caption switches at that frame."""
    out = []
    for idx in range(first, last + 1):
        img = fit(load_frame(beat, idx))
        text = cap
        if cap_from and idx >= cap_from[0]:
            text = cap_from[1]
        if text:
            img = caption(img, text)
        out.append((img, hold))
    return out


SCENES = []


def scene_title():
    return [("card", title_card, 120)]


def scene_closing():
    return [("card", closing_card, 240)]


PLAN = [
    ("title", None),
    ("seg", ("1_cold_open", 3, 32, 10,
             "Every five minutes, a new prediction round on real Solana pools.")),
    ("seg2", ("reshoot_r1", 0, 20, 37,
              "A new round locks its start price - ZEC / SOL at $787.5903.",
              (8, "Bets land on UP and DOWN - the multiplier moves with the crowd."),
              (16, "Our call: 50 credits on DOWN."))),
    ("seg", ("reshoot_r1", 38, 50, 28,
             "At 70% the round closes. No more bets - just the wait.")),
    ("seg2", ("reshoot_r1", 55, 75, 26,
              "The price settles below the start - DOWN wins.",
              (66, "Winners split the losing pool: our 50 came back as 106."),
              None)),
    ("seg", ("reshoot_winafter", 2, 13, 15,
             "Balance, score and streak update - the round joins the history.")),
    ("seg2", ("5_signal", 0, 14, 32,
              "The same scoring as LongTail Scout, computed live.",
              (7, "Seven rules, points and reasons - WATCH at 60+."),
              None)),
    ("seg", ("6_board_faucet", 2, 8, 20,
             "A leaderboard tracks score, streaks and wins.")),
    ("seg", ("6_board_faucet", 30, 38, 22,
             "Down to your last 100 credits?")),
    ("seg", ("6_board_faucet", 46, 54, 22,
             "The faucet tops you up - play credits only.")),
    ("seg", ("6_board_faucet", 70, 80, 18,
             "...and you are straight back in.")),
    ("closing", None),
]


def build():
    cache = {}
    seq_idx = 0

    def emit(img, hold):
        nonlocal seq_idx
        h = hashlib.md5(img.resize((320, 180)).tobytes()).hexdigest()
        if h not in cache:
            p = os.path.join(UNIQUE, h + ".png")
            img.save(p)
            cache[h] = p
        for _ in range(hold):
            link = os.path.join(SEQ, f"f{seq_idx:05d}.png")
            if os.path.islink(link) or os.path.exists(link):
                os.remove(link)
            os.symlink(cache[h], link)
            seq_idx += 1

    for kind, spec in PLAN:
        if kind == "title":
            n = 120
            for i in range(n):
                emit(title_card(i, n), 1)
        elif kind == "closing":
            n = 240
            for i in range(n):
                emit(closing_card(i, n), 1)
        elif kind == "seg":
            beat, first, last, hold, cap = spec
            items = seg(beat, first, last, hold, cap)
            total = len(items) * hold
            j = 0
            for img, hd in items:
                for _ in range(hd):
                    emit(blend_to_bg(img, fade_alpha(j, total)), 1)
                    j += 1
        elif kind == "seg2":
            beat, first, last, hold, cap1, sw1, sw2 = spec
            caps = [(first, cap1)]
            if sw1:
                caps.append(sw1)
            if sw2:
                caps.append(sw2)
            items = []
            for idx in range(first, last + 1):
                img = fit(load_frame(beat, idx))
                text = cap1
                for at, t in caps:
                    if idx >= at:
                        text = t
                img = caption(img, text)
                items.append((img, hold))
            total = len(items) * hold
            j = 0
            for img, hd in items:
                for _ in range(hd):
                    emit(blend_to_bg(img, fade_alpha(j, total)), 1)
                    j += 1
        print("scene done:", kind, "frames so far:", seq_idx, flush=True)

    out = os.path.join(OUT_DIR, "five-minute-forecast-demo.mp4")
    cmd = ["ffmpeg", "-y", "-framerate", str(FPS),
           "-i", os.path.join(SEQ, "f%05d.png"),
           "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", out]
    subprocess.run(cmd, check=True)
    print("wrote", out, "duration", seq_idx / FPS, "s")


if __name__ == "__main__":
    build()
