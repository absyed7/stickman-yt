import math
import subprocess
from PIL import Image, ImageDraw

W, H, FPS, SECONDS = 1280, 720, 30, 5
BG, INK, GROUND = (245, 245, 240), (20, 20, 20), (90, 90, 90)


def point(x, y, angle, length):
    a = math.radians(angle)
    return (x + length * math.sin(a), y + length * math.cos(a))


def draw_frame(t):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    phase = 2 * math.pi * 1.2 * t
    swing = 35 * math.sin(phase)
    bob = abs(math.sin(phase)) * 10

    hip = (W / 2, 420 - bob)
    neck = (hip[0], hip[1] - 120)
    shoulder = (neck[0], neck[1] + 20)
    ground_y = hip[1] + 110 + bob

    # background: scrolling ground, posts, clouds
    d.line([(0, ground_y), (W, ground_y)], fill=GROUND, width=4)
    for k in range(8):
        x = (k * 220 - t * 180) % (W + 220) - 110
        d.line([(x, ground_y), (x, ground_y - 60)], fill=GROUND, width=4)
    for k in range(4):
        x = (k * 400 - t * 40) % (W + 400) - 200
        y = 120 + (k % 2) * 60
        d.ellipse([x, y, x + 140, y + 50], outline=GROUND, width=3)

    # stickman
    d.line([hip, neck], fill=INK, width=8)                      # body
    d.ellipse([neck[0] - 32, neck[1] - 64, neck[0] + 32, neck[1]],
              outline=INK, width=8, fill=BG)                    # head
    for s in (swing, -swing):
        d.line([hip, point(*hip, s, 110)], fill=INK, width=8)   # legs
        d.line([shoulder, point(*shoulder, -s, 85)], fill=INK, width=8)  # arms
    return img


def main():
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "stickman.mp4"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(FPS * SECONDS):
        p.stdin.write(draw_frame(i / FPS).tobytes())
    p.stdin.close()
    p.wait()


if __name__ == "__main__":
    main()
