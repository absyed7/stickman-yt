"""Test: AI background (Cloudflare) + smoothly animated character."""
import base64, io, json, math, os, subprocess, textwrap, time
import urllib.request, urllib.error
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SECONDS = 1280, 720, 30, 8
SS = 3                      # supersampling for smooth edges
CW, CH = 420, 620           # character canvas (local units)
FOOT = (210, 585)           # where the feet touch the ground (local)
CHAR_SCALE = 1.0
INK, SKIN, SHIRT, HAT = (25, 20, 25), (252, 250, 245), (46, 160, 150), (45, 45, 58)
HAIR, PANTS, SHOE, BELT, TIE = (92, 58, 36), (52, 58, 96), (96, 62, 40), (110, 74, 44), (176, 42, 48)

PROMPT = os.environ.get(
    "BG_PROMPT",
    "interior of an old gold mine tunnel, warm lantern light, wooden beams, "
    "realistic 3D render, cinematic lighting, highly detailed, no people, no text")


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
    acc = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    if not token or not acc:
        ERRORS.append(f"Secrets khali hain (token len={len(token)}, account len={len(acc)})")
        return None
    ERRORS.append(f"(token len={len(token)}, account len={len(acc)})")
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


def arm(d, shoulder, a1, a2, side):
    s = 1 if side == "r" else -1
    x0, y0 = shoulder
    p1 = (x0 + s * math.sin(math.radians(a1)) * 62, y0 + math.cos(math.radians(a1)) * 62)
    p2 = (p1[0] + s * math.sin(math.radians(a2)) * 58, p1[1] + math.cos(math.radians(a2)) * 58)
    tline(d, p1, p2, 7)                       # forearm (thin, black)
    tline(d, shoulder, p1, 15)                # sleeve outline
    tline(d, shoulder, p1, 8, fill=SHIRT)     # sleeve colour
    circle(d, p2, 11, SKIN, ow=5)             # hand


def poly(d, pts, fill, ow=4):
    sp = [S(p) for p in pts]
    d.polygon(sp, fill=fill)
    d.line(sp + [sp[0]], fill=INK, width=int(ow * SS), joint="curve")


def blink(t):
    for bt in (1.3, 3.7, 6.2):
        dd = abs(t - bt)
        if dd < 0.09:
            return max(0.08, dd / 0.09)
    return 1.0


def talk(t):
    gate = 0.0
    for a, b in ((0.6, 4.4), (5.0, 7.6)):
        gate = max(gate, smooth((t - a) / 0.2) * smooth((b - t) / 0.2))
    o = math.sin(2 * math.pi * 5.5 * t) * 0.6 + math.sin(2 * math.pi * 2.3 * t + 1) * 0.4
    return max(0.0, o) * gate


# --------------------------------------------------------------- character
def draw_character(t):
    img = Image.new("RGBA", (CW * SS, CH * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    breath = math.sin(2 * math.pi * 0.35 * t)
    bob = 2.5 * breath
    sway = 3 * math.sin(2 * math.pi * 0.2 * t)
    hip = (210 + sway * 0.4, 430 + bob)
    sy = hip[1] - 112
    fx, fy = FOOT

    # ground shadow
    x, y = S((fx, fy + 6))
    d.ellipse([x - 95 * SS, y - 14 * SS, x + 95 * SS, y + 14 * SS], fill=(0, 0, 0, 70))

    # legs (trousers) + shoes
    for sx in (-1, 1):
        foot = (fx + sx * 36, fy)
        top = (hip[0] + sx * 16, hip[1])
        tline(d, top, foot, 17)
        tline(d, top, foot, 10, fill=PANTS)
        x, y = S((foot[0] + 10, foot[1] - 2))
        d.ellipse([x - 27 * SS, y - 12 * SS, x + 27 * SS, y + 11 * SS], fill=SHOE, outline=INK, width=4 * SS)

    # arms
    ra = kf(t, [(0, (12, 8)), (1.8, (12, 8)), (2.6, (112, 96)), (4.6, (112, 96)),
                (4.75, (112, 96)), (5.4, (12, 8))])
    ra = (ra[0], ra[1] + (math.sin(2 * math.pi * 2 * t) * 3 if 2.6 < t < 4.6 else 0))
    la = kf(t, [(0, (12, 8)), (5.3, (12, 8)), (6.1, (68, 140)), (7.0, (68, 140)), (7.9, (14, 10))])
    la = (la[0] + 2 * math.sin(2 * math.pi * 0.5 * t), la[1])
    arm(d, (hip[0] - 34, sy), la[0], la[1], "l")

    # torso (shirt) + belt + collar + tie
    x0, y0 = S((hip[0] - 36, sy - 8))
    x1, y1 = S((hip[0] + 36, hip[1] + 12))
    d.rounded_rectangle([x0, y0, x1, y1], radius=18 * SS, fill=SHIRT, outline=INK, width=6 * SS)
    d.rounded_rectangle([*S((hip[0] - 35, hip[1] - 8)), *S((hip[0] + 35, hip[1] + 9))],
                        radius=4 * SS, fill=BELT, outline=INK, width=4 * SS)
    d.rectangle([*S((hip[0] - 6, hip[1] - 5)), *S((hip[0] + 6, hip[1] + 6))], fill=(230, 190, 70), outline=INK, width=2 * SS)
    poly(d, [(hip[0] - 20, sy - 6), (hip[0] - 3, sy - 6), (hip[0], sy + 22)], (245, 245, 240), 3)
    poly(d, [(hip[0] + 20, sy - 6), (hip[0] + 3, sy - 6), (hip[0], sy + 22)], (245, 245, 240), 3)
    poly(d, [(hip[0] - 5, sy + 4), (hip[0] + 5, sy + 4), (hip[0] + 7, sy + 46), (hip[0], sy + 56), (hip[0] - 7, sy + 46)], TIE, 3)
    for k in range(2):
        circle(d, (hip[0] + 20, sy + 32 + k * 24), 3, (240, 240, 235), ow=2)

    # right arm (in front of torso)
    arm(d, (hip[0] + 34, sy), ra[0], ra[1], "r")

    # head
    hx, hy = hip[0] + sway, sy - 78 + bob * 0.6

    # hair tufts behind the head
    for ang in (-168, -152, -136, -44, -28, -12):
        a1, a2 = math.radians(ang - 7), math.radians(ang + 7)
        am = math.radians(ang + (-6 if ang < -90 else 6))
        poly(d, [(hx + 66 * math.cos(a1), hy + 66 * math.sin(a1)),
                 (hx + 96 * math.cos(am), hy + 96 * math.sin(am)),
                 (hx + 66 * math.cos(a2), hy + 66 * math.sin(a2))], HAIR, 4)
    # ears
    for sx in (-1, 1):
        circle(d, (hx + sx * 69, hy + 8), 13, SKIN, ow=5)
    circle(d, (hx, hy), 70, SKIN, ow=7)

    # fringe
    poly(d, [(hx - 54, hy - 56), (hx - 36, hy - 34), (hx - 20, hy - 50), (hx - 2, hy - 32),
             (hx + 16, hy - 50), (hx + 34, hy - 34), (hx + 54, hy - 56)], HAIR, 4)

    # brows + eyes (white + pupil, look where the arm points)
    raise_ = kf(t, [(0, (0,)), (2.0, (0,)), (2.7, (7,)), (4.5, (7,)), (5.2, (0,))])[0]
    gaze = kf(t, [(0, (0,)), (2.0, (0,)), (2.7, (4,)), (4.5, (4,)), (5.2, (0,)), (6.0, (-3,)), (7.0, (-3,)), (7.8, (0,))])[0]
    gaze += 1.5 * math.sin(2 * math.pi * 0.3 * t)
    e = blink(t)
    for sx in (-1, 1):
        ex = hx + sx * 25
        tline(d, (ex - 13, hy - 27 - raise_), (ex + 13, hy - 27 - raise_ - sx * 3), 5)
        x, y = S((ex, hy - 6))
        if e > 0.35:
            d.ellipse([x - 12 * SS, y - 14 * SS * e, x + 12 * SS, y + 14 * SS * e],
                      fill=(255, 255, 255), outline=INK, width=3 * SS)
            px = x + gaze * SS
            d.ellipse([px - 5.5 * SS, y - 6 * SS * e, px + 5.5 * SS, y + 6 * SS * e], fill=INK)
        else:
            d.line([x - 12 * SS, y, x + 12 * SS, y], fill=INK, width=4 * SS)

    # nose
    circle(d, (hx + 3, hy + 12), 6, SKIN, ow=4)

    # mouth
    o = talk(t)
    if o < 0.1:
        x0, y0 = S((hx - 17, hy + 16))
        x1, y1 = S((hx + 17, hy + 42))
        d.arc([x0, y0, x1, y1], 25, 155, fill=INK, width=5 * SS)
    else:
        x0, y0 = S((hx - 14, hy + 32))
        x1, y1 = S((hx + 14, hy + 32 + 6 + 20 * o))
        d.ellipse([x0, y0, x1, y1], fill=(70, 25, 30), outline=INK, width=4 * SS)
    # moustache
    for sx in (-1, 1):
        x, y = S((hx + sx * 13, hy + 25))
        d.ellipse([x - 15 * SS, y - 6 * SS, x + 15 * SS, y + 6 * SS], fill=(60, 36, 24), outline=INK, width=2 * SS)

    # top hat
    d.rounded_rectangle([*S((hx - 42, hy - 128)), *S((hx + 42, hy - 62))], radius=8 * SS,
                        fill=HAT, outline=INK, width=5 * SS)
    d.rectangle([*S((hx - 41, hy - 80)), *S((hx + 41, hy - 68))], fill=(170, 40, 45))
    d.line([S((hx - 30, hy - 120)), S((hx - 30, hy - 90))], fill=(95, 95, 112), width=4 * SS)
    x, y = S((hx, hy - 62))
    d.ellipse([x - 66 * SS, y - 11 * SS, x + 66 * SS, y + 11 * SS], fill=HAT, outline=INK, width=5 * SS)
    return img


# ------------------------------------------------------------------ camera
def make_camera(bg):
    bw, bh = bg.size
    target_w = 2560
    bg = bg.resize((target_w, int(bh * target_w / bw)), Image.LANCZOS)
    bw, bh = bg.size
    cw0 = bw
    ch0 = cw0 * H / W
    if ch0 > bh:
        ch0 = bh
        cw0 = ch0 * W / H

    def cam(t):
        z = 1.0 + 0.12 * smooth(t / SECONDS)
        cw, ch = cw0 / z, ch0 / z
        cx, cy = (bw - cw) / 2, (bh - ch) / 2
        frame = bg.transform((W, H), Image.Transform.AFFINE,
                             (cw / W, 0, cx, 0, ch / H, cy), resample=Image.Resampling.BICUBIC)
        return frame, z
    return cam, bg


def main():
    t0 = time.time()
    bg = gen_background(PROMPT) or fallback_background()
    bg.save("bg.png")
    cam, _ = make_camera(bg)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
           "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", "scene.mp4"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    fx0, fy0 = W * 0.32, H * 0.90
    for i in range(FPS * SECONDS):
        t = i / FPS
        frame, z = cam(t)
        ch_img = draw_character(t)
        sc = CHAR_SCALE * z
        size = (int(CW * sc), int(CH * sc))
        ch_img = ch_img.resize(size, Image.LANCZOS)
        fx = W / 2 + (fx0 - W / 2) * z
        fy = H / 2 + (fy0 - H / 2) * z
        pos = (int(fx - FOOT[0] * sc), int(fy - FOOT[1] * sc))
        frame.paste(ch_img, pos, ch_img)
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    p.wait()
    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
