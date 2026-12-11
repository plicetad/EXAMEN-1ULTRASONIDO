"""Genera sellos animados (PNG RGBA) sincronizados con la voz en off. Uso: python3 sellos.py"""
import numpy as np, subprocess, random, math, os, shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FPS, W, H = 24, 1280, 720
VOZ_OFFSET = 24.35 + 0.40          # inicio de la voz en el video final (corte + respiro)
T0 = VOZ_OFFSET                     # la secuencia de sellos arranca con la voz
END = float(subprocess.check_output(
    "ffprobe -v error -show_entries format=duration -of csv=p=0 video_final_reflexion.mp4",
    shell=True).strip())
FONT = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
RED, WHITE = (232, 17, 45), (255, 255, 255)

# --- tiempos de cada frase dentro de voz.wav (pausas medidas) ---
raw = subprocess.run("ffmpeg -v error -i voz.wav -ac 1 -ar 16000 -f s16le -", shell=True, capture_output=True).stdout
x = np.frombuffer(raw, np.int16).astype(float) / 32768
n = len(x) // 160
e = 20 * np.log10(np.sqrt((x[:n*160].reshape(n, 160) ** 2).mean(1)) + 1e-9)
lo, hi = int(5.8 / .01), int(6.1 / .01)
d_start = (lo + int(np.argmin(np.convolve(e[lo:hi], np.ones(5) / 5, "same")))) * .01   # valle entre "intencionalmente" y "molestar"
print("inicio de 'molestar' en la voz:", round(d_start, 2))
STAMPS = [  # (inicio en voz.wav, líneas)
    (0.00, ["CUANDO LE PISAS", "LA COLA AL PERRO"]),
    (1.98, ["NO TE ENOJES POR", "SU REACCIÓN"]),
    (4.22, ["PIENSA ANTES DE", "INTENCIONALMENTE"]),
    (d_start, ["MOLESTAR A", "LOS DEMÁS"]),
]

# --- tamaño de letra común: la línea más ancha mide ~800 px ---
def fnt(s): return ImageFont.truetype(FONT, s)
widest = max((l for _, ls in STAMPS for l in ls), key=lambda l: fnt(100).getlength(l))
SIZE = int(100 * 800 / fnt(100).getlength(widest))
F = fnt(SIZE)
random.seed(7); np.random.seed(7)

def make_stamp(lines):
    pad, lh = 46, int(SIZE * 1.12)
    tw = max(F.getlength(l) for l in lines)
    w, h = int(tw + pad * 2 + 40), int(lh * len(lines) + pad * 2)
    m = 30
    im = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
    ink = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ink)
    d.rounded_rectangle([m, m, m + w, m + h], 26, outline=RED + (255,), width=12)
    d.rounded_rectangle([m + 24, m + 24, m + w - 24, m + h - 24], 14, outline=RED + (255,), width=4)
    for i, l in enumerate(lines):
        d.text((m + w / 2, m + pad + lh * i + lh / 2), l, font=F, fill=RED + (255,), anchor="mm")
    # contorno blanco grueso (legible sobre cualquier fondo) + sombra
    a = ink.split()[3]
    halo = a.filter(ImageFilter.MaxFilter(11))
    shadow = halo.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * .55))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(Image.new("RGBA", im.size, (0, 0, 0, 255)), (14, 14), shadow)
    out.paste(Image.new("RGBA", im.size, WHITE + (255,)), (0, 0), halo)
    out.alpha_composite(ink)
    # desgaste de tinta (textura de sello)
    noise = Image.fromarray((np.random.rand(out.height // 3 + 1, out.width // 3 + 1) * 255).astype("uint8")).resize(out.size, Image.BICUBIC)
    noise = noise.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: 0 if v < 28 else 255)
    al = np.minimum(np.array(out.split()[3]), np.array(noise))
    out.putalpha(Image.fromarray(al))
    return out

bases = [make_stamp(ls) for _, ls in STAMPS]
starts = [int(round(((VOZ_OFFSET + t) - T0) * FPS)) for t, _ in STAMPS]
ANGLE = -6
# curva de impacto: (escala, opacidad, dx, dy)
IMPACT = [(2.1, .0, 0, 0), (1.65, .55, 0, 0), (1.25, .95, 0, 0), (.93, 1, 0, 0), (1.04, 1, -9, 5),
          (.99, 1, 7, -4), (1.0, 1, -4, 3), (1.0, 1, 2, -1)]

shutil.rmtree("sellos_frames", ignore_errors=True); os.makedirs("sellos_frames")
nframes = int(math.ceil((END - T0) * FPS))
for f in range(nframes):
    cv = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    k = max(i for i, s in enumerate(starts) if s <= f) if f >= starts[0] else None
    if k is not None:
        age = f - starts[k]
        s, op, dx, dy = IMPACT[min(age, len(IMPACT) - 1)]
        b = bases[k]
        sw, sh = int(b.width * s), int(b.height * s)
        im = b.resize((sw, sh), Image.LANCZOS).rotate(ANGLE + (0 if age > 3 else (3 - age) * 1.2), expand=True, resample=Image.BICUBIC)
        if op < 1:
            im.putalpha(im.split()[3].point(lambda v: int(v * op)))
        cv.alpha_composite(im, (W // 2 - im.width // 2 + dx, int(H * .76) - im.height // 2 + dy)) if (W // 2 - im.width // 2 + dx) >= 0 and (int(H * .76) - im.height // 2 + dy) >= 0 else \
            cv.paste(im, (W // 2 - im.width // 2 + dx, int(H * .76) - im.height // 2 + dy), im)
    cv.save(f"sellos_frames/{f:04d}.png")
print("frames:", nframes, "tamaño letra:", SIZE, "inicios(frames):", starts)
