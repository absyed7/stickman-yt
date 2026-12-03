"""Test: AI background (Cloudflare) + smoothly animated character."""
import base64, io, json, math, os, subprocess, time
import urllib.request, urllib.error
from PIL import Image, ImageDraw

W, H, FPS, SECONDS = 1280, 720, 30, 8
SS = 3                      # supersampling for smooth edges
CW, CH = 420, 620           # character canvas (local units)
FOOT = (210, 585)           # where the feet touch the ground (local)
CHAR_SCALE = 1.0
INK, SKIN, SHIRT, HAT = (25, 20, 25), (252, 250, 245), (46, 160, 150), (45, 45, 58)

PROMPT = os.environ.get(
    "BG_PROMPT",
    "interior of an old gold mine tunnel, warm lantern light, wooden beams, "
    "realistic 3D render, cinematic lighting, highly detailed, no people, no text")


# ---------------------------------------------------------------- background
def gen_background(prompt):
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    acc = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not token or not acc:
        print("!! Cloudflare secrets nahi mile, fallback background use ho raha hai")
        return None
    url = (f"https://api.cloudflare.com/client/v4/accounts/{acc}"
           "/ai/run/@cf/black-forest-labs/flux-1-schnell")
    req = urllib.request.Request(
        url, data=json.dumps({"prompt": prompt, "steps": 6}).encode(),
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body, ctype = r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        print("!! Cloudflare HTTP error", e.code, e.read()[:600])
        return None
    except Exception as e:
        print("!! Cloudflare request fail:", repr(e))
        return None
    try:
        if "json" in ctype:
            data = json.loads(body)
            b64 = (data.get("result") or {}).get("image")
            if not b64:
                print("!! Unexpected response:", str(data)[:600])
                return None
            raw = base64.b64decode(b64)
        else:
            raw = body
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as e:
        print("!! Image decode fail:", repr(e))
        return None


def fallback_background():
    img = Image.new("RGB", (1280, 720))
    d = ImageDraw.Draw(img)
    for y in range(720):
        k = y / 720
        d.line([(0, y), (1280, y)], fill=(int(60 + 120 * k), int(40 + 70 * k), int(30 + 30 * k)))
    d.rectangle([0, 600, 1280, 720], fill=(70, 50, 35))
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
    tline(d, shoulder, p1, 7)
    tline(d, p1, p2, 7)
    circle(d, p2, 10, SKIN, ow=5)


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

    # legs + shoes
    for sx in (-1, 1):
        foot = (fx + sx * 36, fy)
        tline(d, (hip[0] + sx * 16, hip[1]), foot, 8)
        x, y = S((foot[0] + 10, foot[1] - 2))
        d.ellipse([x - 24 * SS, y - 9 * SS, x + 24 * SS, y + 9 * SS], fill=INK)

    # arms (left behind torso)
    ra = kf(t, [(0, (12, 8)), (1.8, (12, 8)), (2.6, (112, 96)), (4.6, (112, 96)),
                (4.75, (112, 96)), (5.4, (12, 8))])
    ra = (ra[0], ra[1] + (math.sin(2 * math.pi * 2 * t) * 3 if 2.6 < t < 4.6 else 0))
    la = kf(t, [(0, (12, 8)), (5.3, (12, 8)), (6.1, (68, 140)), (7.0, (68, 140)), (7.9, (14, 10))])
    la = (la[0] + 2 * math.sin(2 * math.pi * 0.5 * t), la[1])
    arm(d, (hip[0] - 34, sy), la[0], la[1], "l")

    # torso (shirt)
    x0, y0 = S((hip[0] - 36, sy - 8))
    x1, y1 = S((hip[0] + 36, hip[1] + 12))
    d.rounded_rectangle([x0, y0, x1, y1], radius=18 * SS, fill=SHIRT, outline=INK, width=6 * SS)

    # right arm (in front of torso)
    arm(d, (hip[0] + 34, sy), ra[0], ra[1], "r")

    # head
    hx, hy = hip[0] + sway, sy - 78 + bob * 0.6
    circle(d, (hx, hy), 70, SKIN, ow=7)

    # brows (raise while the arm points)
    raise_ = kf(t, [(0, (0,)), (2.0, (0,)), (2.7, (7,)), (4.5, (7,)), (5.2, (0,))])[0]
    for sx in (-1, 1):
        ex = hx + sx * 25
        tline(d, (ex - 12, hy - 24 - raise_), (ex + 12, hy - 24 - raise_ - sx * 2), 5)
        # eyes
        e = blink(t)
        x, y = S((ex, hy - 4))
        d.ellipse([x - 8 * SS, y - 10 * SS * e, x + 8 * SS, y + 10 * SS * e], fill=INK)

    # mouth
    o = talk(t)
    if o < 0.1:
        x0, y0 = S((hx - 17, hy + 14))
        x1, y1 = S((hx + 17, hy + 40))
        d.arc([x0, y0, x1, y1], 25, 155, fill=INK, width=5 * SS)
    else:
        x0, y0 = S((hx - 14, hy + 30))
        x1, y1 = S((hx + 14, hy + 30 + 6 + 20 * o))
        d.ellipse([x0, y0, x1, y1], fill=(70, 25, 30), outline=INK, width=4 * SS)

    # top hat
    circle_rect = S((hx - 42, hy - 128)), S((hx + 42, hy - 62))
    d.rounded_rectangle([*circle_rect[0], *circle_rect[1]], radius=8 * SS, fill=HAT, outline=INK, width=5 * SS)
    d.rectangle([*S((hx - 41, hy - 80)), *S((hx + 41, hy - 68))], fill=(170, 40, 45))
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
