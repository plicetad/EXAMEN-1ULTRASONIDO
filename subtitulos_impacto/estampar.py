#!/usr/bin/env python3
"""Estampa subtitulos de impacto (efecto sello) sobre un video.
Uso: python3 estampar.py <video_in.mp4> <video_out.mp4>
Requiere ffmpeg/ffprobe y Pillow. Los tiempos salen del analisis de voz (ver LEEME.txt)."""
import sys, os, math, random, shutil, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SRC, OUT = sys.argv[1], sys.argv[2]
FPS, W, H = 24, 1280, 720
EXTRA = 0.9                                    # segundos de congelado final para poder leer el ultimo sello
DUR = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", SRC]).strip())
FONT = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
RED, BLUE, GREEN, WHITE = (226, 18, 44), (22, 74, 235), (8, 150, 70), (255, 255, 255)

# (inicio, fin, lineas, color, angulo, desplazamiento_x)   -- tiempos en segundos del video original
STAMPS = [
    (2.55, 3.55, ["SE DEJA", "AYUDAR"],               BLUE, -5, -150),
    (3.62, 5.35, ["LE DIGO LO", "QUE PIENSO"],         BLUE, 4, 150),
    (5.42, 6.15, ["PERSONA", "NEGATIVA"],              RED, -4, -120),
    (6.20, 7.25, ["NO ACEPTA", "CONSEJOS"],            RED, 5, 120),
    (7.45, 8.20, ["SOLO LE", "DIGO"],                  RED, -4, -140),
    (8.20, 9.66, ["LO QUE QUIERE", "ESCUCHAR"],        RED, 3, 0),
    (9.68, DUR + EXTRA, ["ASÍ SOY", "FELIZ"],          GREEN, -4, 0),
]
CY = 606                                         # centro vertical (tercio inferior, bajo el rostro)
random.seed(7); np.random.seed(7)

def make_stamp(lines, col, size):
    F = ImageFont.truetype(FONT, size)
    pad, lh = 40, int(size * 1.12)
    tw = max(F.getlength(l) for l in lines)
    w, h = int(tw + pad * 2 + 30), int(lh * len(lines) + pad * 2)
    m = 34
    ink = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0)); d = ImageDraw.Draw(ink)
    d.rounded_rectangle([m, m, m + w, m + h], 26, outline=col + (255,), width=12)
    d.rounded_rectangle([m + 24, m + 24, m + w - 24, m + h - 24], 14, outline=col + (255,), width=4)
    for i, l in enumerate(lines):
        d.text((m + w / 2, m + pad + lh * i + lh / 2), l, font=F, fill=col + (255,), anchor="mm")
    a = ink.split()[3]
    halo = a.filter(ImageFilter.MaxFilter(11))
    shadow = halo.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * .6))
    out = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    out.paste(Image.new("RGBA", ink.size, (0, 0, 0, 255)), (14, 14), shadow)
    out.paste(Image.new("RGBA", ink.size, WHITE + (255,)), (0, 0), halo)
    out.alpha_composite(ink)
    noise = Image.fromarray((np.random.rand(out.height // 3 + 1, out.width // 3 + 1) * 255).astype("uint8")).resize(out.size, Image.BICUBIC)
    noise = noise.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: 0 if v < 26 else 255)
    out.putalpha(Image.fromarray(np.minimum(np.array(out.split()[3]), np.array(noise))))
    return out

SIZE = 82
bases = []
for _, _, lines, col, _, _ in STAMPS:
    F = ImageFont.truetype(FONT, SIZE); wmax = max(F.getlength(l) for l in lines)
    bases.append(make_stamp(lines, col, int(SIZE * min(1.0, 640 / wmax))))

IMPACT = [(2.1, .0, 0, 0), (1.65, .55, 0, 0), (1.25, .95, 0, 0), (.93, 1, 0, 0), (1.04, 1, -9, 5), (.99, 1, 7, -4), (1.0, 1, -4, 3), (1.0, 1, 2, -1)]
TOTAL = DUR + EXTRA
nframes = int(math.ceil(TOTAL * FPS))
shutil.rmtree("frames_sellos", ignore_errors=True); os.makedirs("frames_sellos")
for f in range(nframes):
    t = f / FPS; cv = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for (t0, t1, lines, col, ang, dx0), b in zip(STAMPS, bases):
        if not (t0 <= t < t1): continue
        age = int((t - t0) * FPS); s, op, dx, dy = IMPACT[min(age, len(IMPACT) - 1)]
        im = b.resize((int(b.width * s), int(b.height * s)), Image.LANCZOS).rotate(ang + (0 if age > 3 else (3 - age) * 1.2), expand=True, resample=Image.BICUBIC)
        if op < 1: im.putalpha(im.split()[3].point(lambda v: int(v * op)))
        # salida corta (6 cuadros) para que no se encime con el siguiente
        left = (t1 - t) * FPS
        if left < 3 and t1 < TOTAL - .01: im.putalpha(im.split()[3].point(lambda v, k=left / 3: int(v * max(0, k))))
        x, y = int(W / 2 + dx0 - im.width / 2 + dx), int(CY - im.height / 2 + dy)
        cv.alpha_composite(im, (max(x, 0), max(y, 0))) if x >= 0 and y >= 0 else cv.paste(im, (x, y), im)
    cv.save(f"frames_sellos/{f:04d}.png")

# composicion: congela el ultimo fotograma EXTRA segundos y monta los sellos
subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", SRC, "-framerate", str(FPS), "-i", "frames_sellos/%04d.png", "-filter_complex",
    f"[0:v]tpad=stop_mode=clone:stop_duration={EXTRA}[b];[1:v]format=rgba[o];[b][o]overlay=eof_action=pass:format=auto,format=yuv420p[v];[0:a]apad=pad_dur={EXTRA}[a]",
    "-map", "[v]", "-map", "[a]", "-t", f"{TOTAL:.3f}", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", OUT])
shutil.rmtree("frames_sellos")
print("listo:", OUT, round(TOTAL, 2), "s")
