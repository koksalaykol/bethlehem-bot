"""Gonderi gorseli (1080x1350) ve Reels videosu (1080x1920)."""
import subprocess
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

NAVY, GOLD, CREAM, MUTED = "#10233F", "#F6B93B", "#F7F1E3", "#A9B6CA"
ACCENT = {"City": "#F6B93B", "Events": "#FF8A5B", "Weather": "#6EC1FF", "Arts": "#E58CC5",
          "Education": "#7ED6A5", "Community": "#F6B93B", "Business": "#B9A5FF", "Sports": "#FF7C7C"}
W, M = 1080, 84
FPS, SECONDS = 30, 9
SWAP = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
                      "\u2026": "...", "\u00a0": " ", "\u2011": "-"})


def plain(s):
    """Gomulu fontta aksanli harf yok: Café -> Cafe. Gonderi aciklamasinda aksanlar korunur."""
    s = unicodedata.normalize("NFKD", s.translate(SWAP))
    return "".join(c for c in s if c.isascii())


def font(size):
    return ImageFont.load_default(size)


def wrap(d, text, f, width, stroke=0):
    lines, cur = [], ""
    for word in text.split():
        t = f"{cur} {word}".strip()
        if cur and d.textlength(t, font=f) + stroke * 2 > width:
            lines.append(cur)
            cur = word
        else:
            cur = t
    return lines + [cur]


def fit(d, text, width, height, biggest, max_lines):
    """Basligi alana sigana kadar kucultur."""
    for size in range(biggest, 47, -4):
        f = font(size)
        lines = wrap(d, text, f, width, 3)
        if len(lines) <= max_lines and len(lines) * size * 1.16 <= height and \
                all(d.textlength(x, font=f) <= width for x in lines):
            break
    return f, size, lines


def clip(d, text, f, width):
    while d.textlength(text, font=f) > width:
        text = text[:-4].rstrip() + "..."
    return text


def layer(size):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def fade(height):
    """Fotografin altini laciverde baglayan gecis."""
    alpha = Image.linear_gradient("L").resize((W, height))
    img = Image.new("RGBA", (W, height), NAVY)
    img.putalpha(alpha)
    return img


def logo_tab(img, size=150):
    logo = Image.open(Path(__file__).with_name("logo.png")).convert("RGB").resize((size, size), Image.LANCZOS)
    img.paste(logo, (M, 0))


def layout(post, height, photo_h, side=M, bottom=0):
    """Yaziyi ayri katmanlar halinde cizer: [sabit, baslik, madde, madde...]."""
    size = (W, height)
    accent, right = ACCENT[post["category"]], W - side
    base, d = layer(size)
    label, f = post["category"].upper(), font(30)
    top = photo_h - 40
    d.rectangle((M, top, M + d.textlength(label, font=f) + 44, top + 58), fill=accent)
    d.text((M + 22, top + 29), label, font=f, fill=NAVY, anchor="lm", stroke_width=1)
    foot = height - bottom - 62
    if post.get("photo"):
        d.text((M, foot), clip(d, plain(post["photo"]["line"]), font(23), right - M), font=font(23), fill=MUTED, anchor="lm")
        foot -= 38
    d.text((M, foot), clip(d, f"Source: {plain(post['source'])}", font(26), 560), font=font(26), fill=MUTED, anchor="lm")
    d.text((right, foot), "Bethlehem City News", font=font(26), fill=MUTED, anchor="rm")

    head, d = layer(size)
    y = top + 92
    f, s, lines = fit(d, plain(post["headline"]), right - M, 330, 92, 4)
    for x in lines:
        d.text((M, y), x, font=f, fill=CREAM, stroke_width=2)
        y += int(s * 1.16)
    y += 26
    d.line((M, y, right, y), fill=accent, width=4)
    y += 28

    out, f = [base, head], font(35)
    for p in post["points"][:3]:
        rows = wrap(d, plain(p), f, right - M - 40)
        if y + len(rows) * 44 > foot - 30:
            break
        lay, d = layer(size)
        d.rectangle((M, y + 13, M + 15, y + 28), fill=accent)
        for r in rows:
            d.text((M + 40, y), r, font=f, fill=CREAM)
            y += 44
        y += 14
        out.append(lay)
    return out


def render_plain(post, path):
    """Uygun fotograf yoksa kullanilan fotografsiz tasarim."""
    img = Image.new("RGB", (W, 1350), NAVY)
    logo_tab(img, 220)
    for lay in layout(post, 1350, 420):
        img.paste(lay, (0, 0), lay)
    img.save(path, "JPEG", quality=92)


def render(post, path):
    if not post.get("photo"):
        return render_plain(post, path)
    ph = 590
    img = Image.new("RGB", (W, 1350), NAVY)
    img.paste(ImageOps.fit(ImageOps.exif_transpose(Image.open(post["photo"]["file"])).convert("RGB"), (W, ph), Image.LANCZOS), (0, 0))
    f = fade(170)
    img.paste(f, (0, ph - 170), f)
    logo_tab(img)
    for lay in layout(post, 1350, ph):
        img.paste(lay, (0, 0), lay)
    img.save(path, "JPEG", quality=92)


def ease(t, start, length=0.6):
    x = min(1, max(0, (t - start) / length))
    return 1 - (1 - x) ** 3


def render_video(post, path):
    """Fotograf yavasca yaklasir, baslik ve maddeler sirayla gelir."""
    import imageio_ffmpeg
    h, ph = 1920, 820
    photo = ImageOps.exif_transpose(Image.open(post["photo"]["file"])).convert("RGB")
    photo = ImageOps.fit(photo, (int(W * 1.2), int(ph * 1.2)), Image.LANCZOS)
    # Alt 330 ve sag 130 piksel Instagram dugmelerine birakilir.
    layers, shade = layout(post, h, ph, side=130, bottom=330), fade(240)
    starts = [0, 0.3] + [1.6 + 0.9 * n for n in range(len(layers) - 2)]
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{h}", "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-g", "60",
           "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(path)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    done = None  # tum yazilar yerlesince tek katman kullanilir
    try:
        for n in range(FPS * SECONDS):
            t = n / FPS
            z = 1.2 - 0.17 * (t / SECONDS)
            cw, ch = W * z, ph * z
            x, y = (photo.width - cw) / 2, (photo.height - ch) / 2
            frame = Image.new("RGB", (W, h), NAVY)
            frame.paste(photo.resize((W, ph), Image.BILINEAR, box=(x, y, x + cw, y + ch)), (0, 0))
            frame.paste(shade, (0, ph - 240), shade)
            if t > starts[-1] + 0.7:
                if done is None:
                    done = Image.new("RGBA", (W, h), (0, 0, 0, 0))
                    for lay in layers:
                        done.alpha_composite(lay)
                frame.paste(done, (0, 0), done)
            else:
                for lay, s in zip(layers, starts):
                    k = 1 if s == 0 else ease(t, s)
                    if k:
                        a = lay.getchannel("A").point(lambda v, k=k: int(v * k))
                        frame.paste(lay, (0, int(40 * (1 - k))), a)
            p.stdin.write(frame.tobytes())
    finally:
        p.stdin.close()
        code = p.wait()
    if code:
        raise RuntimeError(f"ffmpeg hatasi: {code}")
