"""Scene test: AI background (Cloudflare) + two detailed, smoothly animated characters."""
import base64, io, json, math, os, re, subprocess, textwrap, time
import urllib.request, urllib.error
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H, FPS = 1280, 720, 30
SECONDS = int(os.environ.get("SCENE_SECONDS", 9))
SS = 3                       # supersampling for smooth edges
CW, CH = 440, 640            # character canvas (local units)
CX = 220                     # character centre line
HIP_Y = 440
FOOT = (CX, 600)             # where the feet touch the ground
INK, SKIN = (25, 20, 25), (252, 250, 245)
SKIN_SHADE = (222, 217, 208)

PROMPT = os.environ.get(
    "BG_PROMPT",
    "interior of an old gold mine tunnel, warm lantern light, wooden beams, "
    "realistic 3D render, cinematic lighting, highly detailed, no people, no text")

STAGE_SUFFIX = (", eye-level camera, wide empty flat ground in the foreground filling the bottom third "
                "of the frame, nothing on the floor, clear open space in the centre, no characters, no text")
GROUND_Y = float(os.environ.get("GROUND_Y", "0.88"))   # where feet touch the floor (fraction of frame height)

STYLES = {
    "gent": dict(hat="top", hat_col=(45, 45, 58), band=(170, 40, 45), shirt=(46, 160, 150),
                 hair=(92, 58, 36), pants=(52, 58, 96), shoe=(96, 62, 40),
                 tie=True, mustache=True, glasses=False, suspenders=False),
    "miner": dict(hat="helmet", hat_col=(236, 190, 50), band=None, shirt=(196, 92, 60),
                  hair=(60, 40, 30), pants=(70, 74, 88), shoe=(70, 52, 40),
                  tie=False, mustache=False, glasses=True, suspenders=True),
}

# (brow_tilt, brow_raise, eye_scale, smile)
EMO = {
    "neutral": (0, 0, 1.0, 0.15),
    "happy": (-3, 4, 0.95, 1.0),
    "angry": (9, -3, 0.85, -0.7),
    "surprised": (-2, 11, 1.25, 0.0),
    "sad": (-8, 2, 0.9, -1.0),
}


# ---------------------------------------------------------------- background
ERRORS = []
MODELS = [
    ("@cf/black-forest-labs/flux-1-schnell", {"steps": 6}),
    ("@cf/bytedance/stable-diffusion-xl-lightning", {"width": 1024, "height": 576, "num_steps": 8}),
    ("@cf/stabilityai/stable-diffusion-xl-base-1.0", {"width": 1024, "height": 576, "num_steps": 20}),
]


def try_model(model, extra, prompt, token, acc):
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}"
    payload = {"prompt": prompt, **extra}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    short = model.split("/")[-1]
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body, ctype = r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        ERRORS.append(f"{short}: HTTP {e.code} {e.read()[:200].decode('utf8', 'ignore')}")
        return None
    except Exception as e:
        ERRORS.append(f"{short}: {repr(e)[:200]}")
        return None
    try:
        if "json" in ctype:
            data = json.loads(body)
            b64 = (data.get("result") or {}).get("image")
            if not b64:
                ERRORS.append(f"{short}: unexpected reply {str(data)[:200]}")
                return None
            raw = base64.b64decode(b64)
        else:
            raw = body
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as e:
        ERRORS.append(f"{short}: decode fail {repr(e)[:150]}")
        return None


def gen_background(prompt):
    token = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    raw_acc = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    # account id = exactly 32 hex chars; drop stray characters from a bad copy/paste
    acc = re.sub(r"[^0-9a-fA-F]", "", raw_acc).lower()
    if not token or not raw_acc:
        ERRORS.append(f"Secrets khali hain (token len={len(token)}, account len={len(raw_acc)})")
        return None
    if len(acc) != 32:
        ERRORS.append(f"Account ID 32 hex chars ki honi chahiye, abhi {len(acc)} hai")
        return None
    if acc != raw_acc.lower():
        print("note: account id me extra characters the, script ne saaf kar diye")
    for model, extra in MODELS:
        img = try_model(model, extra, prompt, token, acc)
        if img is not None:
            print("background OK via", model)
            return img
    return None


def fallback_background():
    img = Image.new("RGB", (1280, 720))
    d = ImageDraw.Draw(img)
    for y in range(720):
        k = y / 720
        d.line([(0, y), (1280, y)], fill=(int(60 + 120 * k), int(40 + 70 * k), int(30 + 30 * k)))
    d.rectangle([0, 600, 1280, 720], fill=(70, 50, 35))
    try:
        font = ImageFont.load_default(size=24)
    except TypeError:
        font = ImageFont.load_default()
    y = 20
    d.text((20, y), "AI BACKGROUND FAIL HUA - ye error mujhe bhejein:", fill=(255, 255, 255), font=font)
    y += 40
    for e in ERRORS:
        for line in textwrap.wrap(e, 85):
            d.text((20, y), line, fill=(255, 230, 120), font=font)
            y += 30
    for e in ERRORS:
        print("!!", e)
    return img


# ------------------------------------------------------------------ helpers
def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def kf(t, keys):
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            k = smooth((t - t0) / (t1 - t0))
            return tuple(a + (b - a) * k for a, b in zip(v0, v1))
    return keys[-1][1]


def dark(c, f=0.78):
    return tuple(int(v * f) for v in c)


def S(p):
    return (p[0] * SS, p[1] * SS)


def tline(d, a, b, w, fill=INK):
    d.line([S(a), S(b)], fill=fill, width=int(w * SS))
    r = w * SS / 2
    for p in (a, b):
        x, y = S(p)
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def circle(d, c, r, fill, outline=INK, ow=5):
    x, y = S(c)
    d.ellipse([x - r * SS, y - r * SS, x + r * SS, y + r * SS],
              fill=fill, outline=outline, width=int(ow * SS))


def poly(d, pts, fill, ow=4):
    sp = [S(p) for p in pts]
    d.polygon(sp, fill=fill)
    d.line(sp + [sp[0]], fill=INK, width=int(ow * SS), joint="curve")


def rim(d, c, r, ow, w, start, end, color):
    """shading arc just inside a circle's outline"""
    x, y = S(c)
    rr = (r - ow) * SS
    d.arc([x - rr, y - rr, x + rr, y + rr], start, end, fill=color, width=int(w * SS))


def arm(d, shoulder, a1, a2, side, shirt):
    s = 1 if side == "r" else -1
    x0, y0 = shoulder
    p1 = (x0 + s * math.sin(math.radians(a1)) * 62, y0 + math.cos(math.radians(a1)) * 62)
    p2 = (p1[0] + s * math.sin(math.radians(a2)) * 58, p1[1] + math.cos(math.radians(a2)) * 58)
    tline(d, p1, p2, 7)
    tline(d, shoulder, p1, 15)
    tline(d, shoulder, p1, 8, fill=shirt)
    circle(d, p2, 11, SKIN, ow=5)
    rim(d, p2, 11, 5, 3, 20, 140, SKIN_SHADE)


def leg(d, top, foot, pants, L1=82, L2=82):
    """two-bone leg: constant length, knee bends forward like a real leg"""
    dx, dy = foot[0] - top[0], foot[1] - top[1]
    dist = min(math.hypot(dx, dy), L1 + L2 - 0.01)
    a = (L1 * L1 - L2 * L2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(L1 * L1 - a * a, 0))
    ux, uy = dx / math.hypot(dx, dy), dy / math.hypot(dx, dy)
    base = (top[0] + ux * a, top[1] + uy * a)
    knee = (base[0] + uy * h, base[1] - ux * h)          # forward (+x) when the leg points down
    for w, col in ((17, INK), (10, pants)):
        tline(d, top, knee, w, fill=col)
        tline(d, knee, foot, w, fill=col)


def contact_shadow(frame, fx, fy, sc):
    """soft shadow on the floor under the feet (drawn on the frame, before the character)"""
    w = int(110 * sc)
    bw, bh = w * 2 + 40, int(w * 0.55) + 30
    m = Image.new("L", (bw, bh), 0)
    md = ImageDraw.Draw(m)
    cx, cy = bw // 2, bh // 2
    md.ellipse([cx - w, cy - int(w * 0.22), cx + w, cy + int(w * 0.22)], fill=95)      # ambient
    md.ellipse([cx - int(w * 0.62), cy - int(w * 0.10), cx + int(w * 0.62), cy + int(w * 0.12)], fill=170)  # contact
    m = m.filter(ImageFilter.GaussianBlur(max(3, w * 0.07)))
    frame.paste((0, 0, 0), (int(fx - bw / 2), int(fy - bh / 2 + 6 * sc)), m)


def make_tint(bg):
    """colour/brightness of the scene light, so characters do not look pasted on"""
    r, g, b = bg.resize((1, 1), Image.BOX).getpixel((0, 0))
    mx = max(r, g, b, 1)
    lum = (0.3 * r + 0.59 * g + 0.11 * b) / 255
    bright = max(0.72, min(1.0, 0.62 + 0.9 * lum))
    k = 0.30
    return tuple(int(255 * bright * (1 - k + k * c / mx)) for c in (r, g, b))


def apply_tint(im, tint):
    rgb = ImageChops.multiply(im.convert("RGB"), Image.new("RGB", im.size, tint))
    rgb.putalpha(im.getchannel("A"))
    return rgb


# ------------------------------------------------------------------- actor
class Actor:
    def __init__(self, style, foot, scale, flip, speak, gest_r, gest_l, moods, blinks, phase=0.0):
        self.st = STYLES[style]
        self.foot, self.scale, self.flip = foot, scale, flip
        self.speak, self.gr, self.gl, self.blinks, self.phase = speak, gest_r, gest_l, blinks, phase
        keys = [(0.0, EMO["neutral"])]
        prev = EMO["neutral"]
        for ts, name in moods:
            keys.append((ts, prev))
            keys.append((ts + 0.35, EMO[name]))
            prev = EMO[name]
        self.mood_keys = keys

    def blink(self, t):
        for bt in self.blinks:
            dd = abs(t - bt)
            if dd < 0.09:
                return max(0.08, dd / 0.09)
        return 1.0

    def talk(self, t):
        gate = 0.0
        for a, b in self.speak:
            gate = max(gate, smooth((t - a) / 0.2) * smooth((b - t) / 0.2))
        o = math.sin(2 * math.pi * 5.5 * t) * 0.6 + math.sin(2 * math.pi * 2.3 * t + 1) * 0.4
        return max(0.0, o) * gate

    def draw(self, t):
        st = self.st
        img = Image.new("RGBA", (CW * SS, CH * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        tt = t + self.phase
        bob = 2.5 * math.sin(2 * math.pi * 0.35 * tt)
        sway = 4 * math.sin(2 * math.pi * 0.2 * tt)
        hip = (CX + sway * 0.9, HIP_Y + bob)
        sy = hip[1] - 112
        fx, fy = FOOT
        tilt, raise_, es, smile = kf(t, self.mood_keys)

        # legs (real two-bone legs, feet planted on the floor) + shoes
        for sx in (-1, 1):
            foot = (fx + sx * 36, fy)
            leg(d, (hip[0] + sx * 16, hip[1]), foot, st["pants"])
            x, y = S((foot[0] + 10, foot[1] - 2))
            d.ellipse([x - 27 * SS, y - 12 * SS, x + 27 * SS, y + 11 * SS], fill=st["shoe"], outline=INK, width=4 * SS)
            d.ellipse([x - 20 * SS, y - 9 * SS, x + 4 * SS, y - 3 * SS], fill=tuple(min(255, int(v * 1.3)) for v in st["shoe"]))

        # back arm
        ra, la = kf(t, self.gr), kf(t, self.gl)
        arm(d, (hip[0] - 34, sy), la[0], la[1], "l", st["shirt"])

        # torso + shading + belt
        shirt = st["shirt"]
        d.rounded_rectangle([*S((hip[0] - 36, sy - 8)), *S((hip[0] + 36, hip[1] + 12))],
                            radius=18 * SS, fill=shirt, outline=INK, width=6 * SS)
        tline(d, (hip[0] + 24, sy + 10), (hip[0] + 24, hip[1] - 8), 9, fill=dark(shirt))
        if st["suspenders"]:
            for sx in (-1, 1):
                tline(d, (hip[0] + sx * 18, sy - 6), (hip[0] + sx * 18, hip[1] - 8), 11, fill=INK)
                tline(d, (hip[0] + sx * 18, sy - 6), (hip[0] + sx * 18, hip[1] - 8), 6, fill=(120, 76, 44))
        d.rounded_rectangle([*S((hip[0] - 35, hip[1] - 8)), *S((hip[0] + 35, hip[1] + 9))],
                            radius=4 * SS, fill=(110, 74, 44), outline=INK, width=4 * SS)
        d.rectangle([*S((hip[0] - 6, hip[1] - 5)), *S((hip[0] + 6, hip[1] + 6))],
                    fill=(230, 190, 70), outline=INK, width=2 * SS)
        if st["tie"]:
            poly(d, [(hip[0] - 20, sy - 6), (hip[0] - 3, sy - 6), (hip[0], sy + 22)], (245, 245, 240), 3)
            poly(d, [(hip[0] + 20, sy - 6), (hip[0] + 3, sy - 6), (hip[0], sy + 22)], (245, 245, 240), 3)
            poly(d, [(hip[0] - 5, sy + 4), (hip[0] + 5, sy + 4), (hip[0] + 7, sy + 46),
                     (hip[0], sy + 56), (hip[0] - 7, sy + 46)], (176, 42, 48), 3)
        else:
            poly(d, [(hip[0] - 16, sy - 6), (hip[0] - 2, sy - 6), (hip[0] - 4, sy + 12)], dark(shirt, 0.9), 3)
            poly(d, [(hip[0] + 16, sy - 6), (hip[0] + 2, sy - 6), (hip[0] + 4, sy + 12)], dark(shirt, 0.9), 3)
            tline(d, (hip[0], sy + 8), (hip[0], hip[1] - 10), 3, fill=dark(shirt, 0.6))

        # front arm
        arm(d, (hip[0] + 34, sy), ra[0], ra[1], "r", shirt)

        # head
        hx, hy = hip[0] + sway, sy - 78 + bob * 0.6
        hair = st["hair"]
        for ang in (-168, -152, -136, -44, -28, -12):
            a1, a2 = math.radians(ang - 7), math.radians(ang + 7)
            am = math.radians(ang + (-6 if ang < -90 else 6))
            poly(d, [(hx + 66 * math.cos(a1), hy + 66 * math.sin(a1)),
                     (hx + 96 * math.cos(am), hy + 96 * math.sin(am)),
                     (hx + 66 * math.cos(a2), hy + 66 * math.sin(a2))], hair, 4)
        for sx in (-1, 1):
            circle(d, (hx + sx * 69, hy + 8), 13, SKIN, ow=5)
            circle(d, (hx + sx * 69, hy + 8), 6, SKIN_SHADE, outline=SKIN_SHADE, ow=1)
        circle(d, (hx, hy), 70, SKIN, ow=7)
        rim(d, (hx, hy), 70, 7, 16, 10, 100, SKIN_SHADE)       # cel shadow bottom-right
        rim(d, (hx, hy), 70, 7, 9, -5, 118, SKIN_SHADE)
        poly(d, [(hx - 54, hy - 56), (hx - 36, hy - 34), (hx - 20, hy - 50), (hx - 2, hy - 32),
                 (hx + 16, hy - 50), (hx + 34, hy - 34), (hx + 54, hy - 56)], hair, 4)
        tline(d, (hx - 30, hy - 48), (hx - 22, hy - 42), 3, fill=tuple(min(255, int(v * 1.5)) for v in hair))

        # cheeks when happy
        if smile > 0.5:
            for sx in (-1, 1):
                x, y = S((hx + sx * 42, hy + 22))
                d.ellipse([x - 12 * SS, y - 7 * SS, x + 12 * SS, y + 7 * SS], fill=(246, 190, 180, 150))

        # brows + eyes
        gaze = 3.5 + 1.5 * math.sin(2 * math.pi * 0.3 * tt)
        e = self.blink(t)
        for sx in (-1, 1):
            ex = hx + sx * 25
            y0 = hy - 27 - raise_
            y_in, y_out = y0 + tilt, y0 - tilt * 0.4
            tline(d, (ex + sx * 13, y_out), (ex - sx * 13, y_in), 5, fill=dark(hair, 0.55))
            x, y = S((ex, hy - 6))
            if e > 0.35:
                rx, ry = 12 * es, 14 * es * e
                d.ellipse([x - rx * SS, y - ry * SS, x + rx * SS, y + ry * SS],
                          fill=(255, 255, 255), outline=INK, width=3 * SS)
                px = x + gaze * SS
                d.ellipse([px - 5.5 * SS, y - 6 * SS * e * es, px + 5.5 * SS, y + 6 * SS * e * es], fill=INK)
                d.ellipse([px - 1 * SS, y - 4 * SS * e, px + 3 * SS, y - 0.5 * SS * e], fill=(255, 255, 255))
            else:
                d.line([x - 12 * SS, y, x + 12 * SS, y], fill=INK, width=4 * SS)
            if st["glasses"]:
                circle(d, (ex, hy - 6), 19, None, outline=INK, ow=3)
        if st["glasses"]:
            tline(d, (hx - 6, hy - 8), (hx + 6, hy - 8), 3)

        # nose
        circle(d, (hx + 3, hy + 12), 6, SKIN, ow=4)

        # mouth
        o = self.talk(t)
        if o < 0.1:
            if smile >= -0.15:
                x0, y0m = S((hx - 18, hy + 14))
                x1, y1m = S((hx + 18, hy + 14 + 18 + 14 * smile))
                d.arc([x0, y0m, x1, y1m], 20, 160, fill=INK, width=5 * SS)
            else:
                x0, y0m = S((hx - 16, hy + 34))
                x1, y1m = S((hx + 16, hy + 34 + 14 + 10 * (-smile)))
                d.arc([x0, y0m, x1, y1m], 200, 340, fill=INK, width=5 * SS)
        else:
            wd = 14 + 4 * max(0, smile)
            x0, y0m = S((hx - wd, hy + 32))
            x1, y1m = S((hx + wd, hy + 32 + 6 + 20 * o))
            d.ellipse([x0, y0m, x1, y1m], fill=(70, 25, 30), outline=INK, width=4 * SS)
            if o > 0.3:
                d.rectangle([x0 + 5 * SS, y0m + 3 * SS, x1 - 5 * SS, y0m + 7 * SS], fill=(255, 255, 255))
        if st["mustache"]:
            for sx in (-1, 1):
                x, y = S((hx + sx * 13, hy + 25))
                d.ellipse([x - 15 * SS, y - 6 * SS, x + 15 * SS, y + 6 * SS],
                          fill=(60, 36, 24), outline=INK, width=2 * SS)

        # hats
        hc = st["hat_col"]
        if st["hat"] == "top":
            d.rounded_rectangle([*S((hx - 42, hy - 128)), *S((hx + 42, hy - 62))], radius=8 * SS,
                                fill=hc, outline=INK, width=5 * SS)
            tline(d, (hx + 30, hy - 120), (hx + 30, hy - 90), 6, fill=dark(hc, 0.7))
            d.rectangle([*S((hx - 41, hy - 80)), *S((hx + 41, hy - 68))], fill=st["band"])
            d.line([S((hx - 30, hy - 120)), S((hx - 30, hy - 90))], fill=(95, 95, 112), width=4 * SS)
            x, y = S((hx, hy - 62))
            d.ellipse([x - 66 * SS, y - 11 * SS, x + 66 * SS, y + 11 * SS], fill=hc, outline=INK, width=5 * SS)
        else:
            d.pieslice([*S((hx - 72, hy - 108)), *S((hx + 72, hy - 4))], 180, 360, fill=hc, outline=INK, width=5 * SS)
            d.arc([*S((hx - 60, hy - 100)), *S((hx + 40, hy - 30))], 200, 280, fill=(255, 235, 150), width=5 * SS)
            d.rounded_rectangle([*S((hx - 78, hy - 58)), *S((hx + 78, hy - 44))], radius=6 * SS,
                                fill=dark(hc, 0.85), outline=INK, width=5 * SS)
            circle(d, (hx, hy - 82), 13, (255, 250, 220), ow=4)
            circle(d, (hx, hy - 82), 6, (255, 255, 255), outline=(255, 255, 255), ow=1)
        return img


# ------------------------------------------------------------- floor model
def estimate_floor_top(img):
    """Guess where the floor starts (fraction of image height). Returns (fraction, confidence)."""
    n = 160
    rows = list(img.convert("L").resize((1, n), Image.BOX).getdata())
    k, best, by = 5, 0.0, None
    for y in range(int(0.30 * n), int(0.88 * n)):
        d = abs(sum(rows[y:y + k]) / k - sum(rows[y - k:y]) / k)
        if d > best:
            best, by = d, y
    return ((by / n) if by else 0.6), best


# ------------------------------------------------------------------ camera
def make_camera(bg):
    floor_top, conf = estimate_floor_top(bg)
    target_w = 2560
    bg = bg.resize((target_w, int(bg.size[1] * target_w / bg.size[0])), Image.LANCZOS)
    bw, bh = bg.size
    cw0 = bw
    ch0 = cw0 * H / W
    if ch0 > bh:
        ch0 = bh
        cw0 = ch0 * W / H
    # A square AI image is cropped to 16:9. Never crop the middle blindly: that cuts the floor
    # off and the characters float. Put the floor edge at ~62% of the frame instead.
    slack = bh - ch0
    cy0 = floor_top * bh - 0.62 * ch0 if conf > 10 else slack * 0.75
    cy0 = max(0.0, min(slack, cy0))
    x0, y0 = bw / 2, cy0 + ch0 / 2
    if conf > 10:
        view_floor = (floor_top * bh - cy0) / ch0
    else:
        # no floor in the picture: paint a soft ground band so the characters have something to stand on
        print("!! warning: backgrounde me farsh nahi mila, synthetic ground add kiya gaya")
        top = cy0 + 0.80 * ch0
        base = bg.crop((0, int(max(0, top - 0.2 * ch0)), bw, int(top))).resize((1, 1), Image.BOX).getpixel((0, 0))
        ov = Image.new("RGBA", bg.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        fade = 0.05 * ch0
        for yy in range(int(top), bh):
            kk = min(1.0, (yy - top) / fade)
            dk = 0.62 * (1 - 0.25 * (yy - top) / max(1, bh - top))
            od.line([(0, yy), (bw, yy)], fill=tuple(int(c * dk) for c in base) + (int(255 * kk),))
        bg = Image.alpha_composite(bg.convert("RGBA"), ov).convert("RGB")
        view_floor = 0.80
    info = {"floor_top_view": view_floor, "conf": conf, "synthetic": conf <= 10}

    def cam(t):
        z = 1.0 + 0.10 * smooth(t / SECONDS)
        cw, ch = cw0 / z, ch0 / z
        frame = bg.transform((W, H), Image.Transform.AFFINE,
                             (cw / W, 0, x0 - cw / 2, 0, ch / H, y0 - ch / 2),
                             resample=Image.Resampling.BICUBIC)
        return frame, z
    return cam, info


def main():
    t0 = time.time()
    bg_file = os.environ.get("BG_FILE")
    if bg_file and os.path.exists(bg_file):
        bg = Image.open(bg_file).convert("RGB")
    else:
        bg = gen_background(PROMPT + STAGE_SUFFIX) or fallback_background()
    bg.save("bg.png")
    cam, info = make_camera(bg)
    tint = make_tint(bg)
    ground = GROUND_Y
    if info["floor_top_view"] is not None:
        ground = min(0.93, max(GROUND_Y, info["floor_top_view"] + 0.10))
    print(f"floor edge at {info['floor_top_view']} (conf {info['conf']:.0f}); feet line {ground:.2f}")

    gent = Actor("gent", foot=(0.30, ground), scale=0.8, flip=False,
                 speak=[(0.6, 4.4)],
                 gest_r=[(0, (12, 8)), (1.6, (12, 8)), (2.3, (112, 96)), (3.9, (112, 96)), (4.6, (12, 8))],
                 gest_l=[(0, (12, 8)), (5.8, (12, 8)), (6.4, (40, 20)), (8.2, (40, 20)), (8.9, (12, 8))],
                 moods=[(2.0, "happy"), (5.8, "angry")], blinks=[1.3, 3.9, 7.2])
    miner = Actor("miner", foot=(0.72, ground), scale=0.8, flip=True,
                  speak=[(4.9, 8.6)],
                  gest_r=[(0, (12, 8)), (5.0, (12, 8)), (5.6, (100, 150)), (7.2, (100, 150)), (8.0, (12, 8))],
                  gest_l=[(0, (12, 8))],
                  moods=[(2.6, "surprised"), (4.7, "happy")], blinks=[2.2, 5.5, 8.0], phase=1.7)
    actors = [gent, miner]

    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
           "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", "scene.mp4"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(FPS * SECONDS):
        t = i / FPS
        frame, z = cam(t)
        placed = []
        for a in actors:
            sc = a.scale * z
            fx = W / 2 + (a.foot[0] * W - W / 2) * z
            fy = H / 2 + (a.foot[1] * H - H / 2) * z
            contact_shadow(frame, fx, fy, sc)
            placed.append((a, sc, fx, fy))
        for a, sc, fx, fy in placed:
            im = a.draw(t).resize((int(CW * sc), int(CH * sc)), Image.LANCZOS)
            if a.flip:
                im = ImageOps.mirror(im)
            im = apply_tint(im, tint)
            frame.paste(im, (int(fx - FOOT[0] * sc), int(fy - FOOT[1] * sc)), im)
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    p.wait()
    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
