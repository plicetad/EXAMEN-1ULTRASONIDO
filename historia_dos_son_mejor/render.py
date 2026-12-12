#!/usr/bin/env python3
"""Animación vertical 1080x1920 @30fps: "Mejores son dos que uno" (versión propia con personajes originales).
Todo se calcula en función del tiempo t (sin estado), así se puede renderizar en paralelo.
Uso:  python3 render.py frames <t1> <t2> ...  -> PNG de prueba
      python3 render.py video <out.mp4> <t_ini> <t_fin>   (segmento)"""
import sys, math, random, subprocess
import numpy as np, skia

W, H, FPS = 1080, 1920, 30
DUR = 42.6
FONT_B = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
FONT_M = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
TF_B, TF_M = skia.Typeface.MakeFromFile(FONT_B), skia.Typeface.MakeFromFile(FONT_M)

# ───────────────────────── utilidades ─────────────────────────
def C(h, a=255):
    h = h.lstrip('#'); h = ''.join(c*2 for c in h) if len(h)==3 else h; return skia.ColorSetARGB(int(a), int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
def clamp(x, a=0., b=1.): return max(a, min(b, x))
def lerp(a, b, k): return a + (b - a) * k
def sstep(a, b, x): k = clamp((x - a) / (b - a)); return k * k * (3 - 2 * k)
def eio(k): k = clamp(k); return k * k * (3 - 2 * k)
def eout(k): k = clamp(k); return 1 - (1 - k) ** 3
def ein(k): k = clamp(k); return k * k
def eback(k, s=1.9): k = clamp(k) - 1; return k * k * ((s + 1) * k + s) + 1
def P(col, a=255, style=None, w=None, blur=None, cap=None, blend=None, shader=None):
    p = skia.Paint(AntiAlias=True, Color=C(col, a) if isinstance(col, str) else col)
    if style == 's': p.setStyle(skia.Paint.kStroke_Style)
    if w: p.setStrokeWidth(w)
    if cap == 'r': p.setStrokeCap(skia.Paint.kRound_Cap); p.setStrokeJoin(skia.Paint.kRound_Join)
    if blur: p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    if blend == 'add': p.setBlendMode(skia.BlendMode.kPlus)
    if shader: p.setShader(shader)
    return p
def lin(x0, y0, x1, y1, cols, pos=None):
    return skia.GradientShader.MakeLinear([(x0, y0), (x1, y1)], [C(*c) if isinstance(c, tuple) else C(c) for c in cols], pos)
def rad(cx, cy, r, cols, pos=None):
    return skia.GradientShader.MakeRadial((cx, cy), r, [C(*c) if isinstance(c, tuple) else C(c) for c in cols], pos)
def glow(cv, x, y, r, col, a=200, add=True):
    cv.drawCircle(x, y, r, P(col, blend='add' if add else None, shader=rad(x, y, r, [(col, a), (col, 0)])))
def line(cv, x0, y0, x1, y1, p): cv.drawLine(x0, y0, x1, y1, p)
def text(cv, s, x, y, size, col, tf=TF_B, align='c', a=255, blur=None, spacing=0):
    f = skia.Font(tf, size)
    w = sum(f.measureText(ch) + spacing for ch in s) - spacing if spacing else f.measureText(s)
    x0 = x - w / 2 if align == 'c' else (x if align == 'l' else x - w)
    p = P(col, a, blur=blur)
    if spacing:
        for ch in s:
            cv.drawString(ch, x0, y, f, p); x0 += f.measureText(ch) + spacing
    else: cv.drawString(s, x0, y, f, p)
    return w
def tw(s, size, tf=TF_B): return skia.Font(tf, size).measureText(s)
def rrect(cv, x, y, w, h, r, p): cv.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), r, r, p)

# ───────────────────────── geometría del mundo ─────────────────────────
SURF = 815                       # nivel del suelo (izquierda)
SH_L, SH_R = 385, 560            # pozo vertical
FLOOR = 1560                     # fondo del pozo / piso del túnel
CEIL = 1190                      # techo del túnel
SL_A, SL_B = (565., 815.), (1180., 326.)       # ladera
_d = np.array([SL_B[0] - SL_A[0], SL_B[1] - SL_A[1]]); SLD = _d / np.linalg.norm(_d)
SLN = np.array([SLD[1], -SLD[0]])                       # normal hacia el cielo
if SLN[1] > 0: SLN = -SLN
GOLD = (1015., 1488.)
ROCKS = [  # etiqueta, radio, s (posición en la ladera), instante de caída (aterriza), semilla
    ("ENFERMEDAD", 70, 95, -9, 1), ("DEUDAS", 66, 220, 3.9, 2), ("SOLEDAD", 72, 345, 7.9, 3),
    ("FRACASO", 69, 475, 11.9, 4), ("DUDA", 76, 610, 25.0, 5)]
FALL_T = 1.05
ROLL_T0 = 33.0                    # inicio de la caída de rocas al pozo
T_GOLD = 26.0                     # irrumpe el oro
def rock_final(i):
    lab, r, s, *_ = ROCKS[i]; pt = np.array(SL_A) + SLD * s + SLN * (r - 4); return pt
def rock_stack(i):
    return np.array([(SH_L + SH_R) / 2 + 4, FLOOR - ROCKS[i][1] - sum(2 * ROCKS[k][1] * .93 for k in range(i))])

# ───────────────────────── fondo estático ─────────────────────────
def build_bg():
    sf = skia.Surface(W, H); cv = sf.getCanvas(); rnd = random.Random(11)
    # cielo
    cv.drawRect(skia.Rect.MakeWH(W, H), P('#000', shader=lin(0, 0, 0, SURF, ['#03050d', '#070d24', '#101a45', '#2a2f66'], [0, .45, .85, 1])))
    glow(cv, 560, 830, 760, '#5a56c8', 55)             # resplandor horizonte
    # aurora
    for k, (col, y0, amp, ph) in enumerate([('#2de2c8', 330, 70, 0), ('#8b5cff', 400, 60, 2), ('#2de2c8', 470, 40, 4)]):
        pth = skia.Path(); pth.moveTo(-40, y0)
        for x in range(-40, W + 80, 40): pth.lineTo(x, y0 + math.sin(x * .006 + ph) * amp + math.sin(x * .017 + ph) * 18)
        for x in range(W + 40, -80, -40): pth.lineTo(x, y0 + 150 + math.sin(x * .005 + ph + 1) * amp)
        pth.close(); cv.drawPath(pth, P(col, 34, blur=38))
    # estrellas
    for _ in range(260):
        x, y = rnd.uniform(0, W), rnd.uniform(0, 700); r = rnd.choice([1, 1, 1.3, 1.8, 2.4]); a = rnd.randint(110, 255)
        cv.drawCircle(x, y, r, P('#ffffff', a))
        if r > 1.7: glow(cv, x, y, 9, '#9fb4ff', 90)
    # luna
    glow(cv, 880, 410, 330, '#7d8cff', 70); glow(cv, 880, 410, 130, '#d6ddff', 90)
    cv.drawCircle(880, 410, 46, P('#f4f0e2'))
    for (dx, dy, rr) in [(-14, -10, 9), (12, 8, 7), (-6, 16, 5), (16, -16, 4)]: cv.drawCircle(880 + dx, 410 + dy, rr, P('#cfc9b4', 140))
    # montañas lejanas
    m = skia.Path(); m.moveTo(0, SURF)
    for x, y in [(0, 740), (110, 690), (210, 735), (330, 660), (450, 730), (560, 700), (700, 760), (820, 790)]: m.lineTo(x, y)
    m.lineTo(900, SURF); m.close(); cv.drawPath(m, P('#0a0e24'))
    m2 = skia.Path(); m2.moveTo(0, SURF); [m2.lineTo(x, y) for x, y in [(0, 770), (140, 745), (260, 780), (400, 752), (540, 790)]]; m2.lineTo(560, SURF); m2.close(); cv.drawPath(m2, P('#070a1b'))
    # tierra (izquierda + ladera)
    ground = skia.Path(); ground.moveTo(0, SURF); ground.lineTo(SL_A[0], SURF); ground.lineTo(SL_B[0], SL_B[1]); ground.lineTo(W + 100, H + 100); ground.lineTo(0, H + 100); ground.close()
    cv.drawPath(ground, P('#000', shader=lin(0, SURF, 0, H, ['#7a4c2a', '#5b3519', '#3a210f', '#1b0f07'], [0, .35, .75, 1])))
    cv.save(); cv.clipPath(ground, doAntiAlias=True)
    # luz de luna sobre la tierra
    cv.drawRect(skia.Rect.MakeWH(W, H), P('#000', shader=rad(900, 560, 900, [('#9fb0ff', 46), ('#9fb0ff', 0)])))
    for _ in range(900):  # guijarros
        x, y = rnd.uniform(0, W), rnd.uniform(SURF, H); r = rnd.choice([1.5, 2, 2.5, 3.5])
        cv.drawOval(skia.Rect.MakeXYWH(x, y, r * 1.6, r), P(rnd.choice(['#c9a27a', '#e3c9a4', '#8f6a46', '#a9845f']), rnd.randint(70, 190)))
    for k in range(7):  # estratos
        y = SURF + 90 + k * 150; pth = skia.Path(); pth.moveTo(0, y)
        for x in range(0, W + 60, 60): pth.lineTo(x, y + math.sin(x * .01 + k) * 12)
        cv.drawPath(pth, P('#1b0f07', 70, style='s', w=3))
    for _ in range(26):  # raíces
        x = rnd.uniform(0, 380); y = SURF; pth = skia.Path(); pth.moveTo(x, y)
        for j in range(4): x += rnd.uniform(-14, 14); y += rnd.uniform(14, 30); pth.lineTo(x, y)
        cv.drawPath(pth, P('#2a1709', 160, style='s', w=2.2))
    cv.restore()
    # hierba luminosa en el borde
    for x in range(0, SH_L, 7):
        h = rnd.uniform(8, 22); cv.drawLine(x, SURF + 2, x + rnd.uniform(-5, 5), SURF - h, P('#2fd6a2', 150, style='s', w=2, cap='r'))
    for s in range(0, 600, 9):
        b = np.array(SL_A) + SLD * s; h = rnd.uniform(7, 18); n = SLN
        cv.drawLine(b[0], b[1], b[0] + n[0] * h + rnd.uniform(-4, 4), b[1] + n[1] * h, P('#2fd6a2', 130, style='s', w=2, cap='r'))
    # borde de la superficie
    edge = skia.Path(); edge.moveTo(0, SURF); edge.lineTo(SH_L, SURF); edge.moveTo(SH_R, SURF); edge.lineTo(SL_A[0], SURF); edge.lineTo(SL_B[0], SL_B[1])
    cv.drawPath(edge, P('#e0b27a', 120, style='s', w=4, cap='r'))
    # pozo vertical
    cv.drawRect(skia.Rect.MakeLTRB(SH_L, SURF - 1, SH_R, FLOOR), P('#000', shader=lin(0, SURF, 0, FLOOR, ['#0a0603', '#050302'])))
    cv.drawLine(SH_L, SURF, SH_L, FLOOR, P('#2b190b', style='s', w=5)); cv.drawLine(SH_R, SURF, SH_R, FLOOR, P('#2b190b', style='s', w=5))
    # escalera
    for y in range(SURF - 55, FLOOR, 30): cv.drawLine(398, y, 444, y, P('#8c5a26', style='s', w=5, cap='r')); cv.drawLine(398, y - 2, 444, y - 2, P('#e0a35a', 150, style='s', w=1.6))
    for x in (398, 444): cv.drawLine(x, SURF - 60, x, FLOOR, P('#b57530', style='s', w=7, cap='r')); cv.drawLine(x - 1.5, SURF - 60, x - 1.5, FLOOR, P('#f0b872', 120, style='s', w=2))
    # pepita enterrada
    return sf.makeImageSnapshot()

# ───────────────────────── cinemática de personajes ─────────────────────────
def ik2(a, t, l1, l2, sign=1):
    ax, ay = a; dx, dy = t[0] - ax, t[1] - ay; d = max(1e-3, math.hypot(dx, dy)); d = min(d, l1 + l2 - 1e-3)
    ang = math.atan2(dy, dx); cosA = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d); A = math.acos(clamp(cosA, -1, 1))
    ex, ey = ax + l1 * math.cos(ang + sign * A), ay + l1 * math.sin(ang + sign * A)
    # punto final real (limitado por el alcance)
    tx, ty = ax + dx / math.hypot(dx, dy) * d, ay + dy / math.hypot(dx, dy) * d
    return (ex, ey), (tx, ty)
def dk(hexc, f=.55):
    h = hexc.lstrip('#'); return '#%02x%02x%02x' % tuple(int(int(h[i:i+2], 16) * f) for i in (0, 2, 4))
def limb(cv, pts, w, col, outline=None, a=255):
    pth = skia.Path(); pth.moveTo(*pts[0]); [pth.lineTo(*q) for q in pts[1:]]
    cv.drawPath(pth, P(outline or dk(col), a, style='s', w=w + 7, cap='r')); cv.drawPath(pth, P(col, a, style='s', w=w, cap='r'))

class Person:
    def __init__(s, kind): s.kind = kind
    def draw(s, cv, hip, lean, hands, feet, sc=1.0, face=1, head_tilt=0, brow=0, mouth=0, extra=None, flip=False, eyes_closed=False, shoulder_ik=True, arm_sign=(1, 1), prop_behind=None, t=0):
        k = s.kind; pal = PAL[k]
        L_th, L_sh, L_to, L_ua, L_fa, HR = 74 * sc, 74 * sc, 96 * sc, 56 * sc, 58 * sc, 42 * sc
        cv.save()
        if flip: cv.translate(hip[0], 0); cv.scale(-1, 1); cv.translate(-hip[0], 0)
        hx, hy = hip; th = math.radians(lean)
        sh = (hx + L_to * math.sin(th), hy - L_to * math.cos(th))                  # hombros
        hd = math.radians(lean * .6 + head_tilt)
        hc = (sh[0] + (HR * .95) * math.sin(hd), sh[1] - (HR * .95) * math.cos(hd) - 6 * sc)  # centro cabeza
        # piernas (rodillas hacia adelante)
        legs = []
        for i, ft in enumerate(feet):
            kn, ft2 = ik2((hx + (-4 if i == 0 else 4) * sc, hy), ft, L_th, L_sh, sign=-1 if True else 1)
            legs.append((kn, ft2))
        # dibuja pierna trasera primero (la 0)
        for i in (0, 1):
            kn, ft2 = legs[i]; col = pal['pants'] if i else dk(pal['pants'], .8)
            limb(cv, [(hx, hy), kn, ft2], 25 * sc, col)
            sx = 1; cv.drawOval(skia.Rect.MakeXYWH(ft2[0] - 13 * sc, ft2[1] - 9 * sc, 38 * sc, 16 * sc), P(pal['boot']));
        # brazo trasero
        arms = []
        for i, hn in enumerate(hands):
            off = (-8 if i == 0 else 8) * sc
            a0 = (sh[0] + off * math.cos(th), sh[1] + off * math.sin(th) + 6 * sc)
            el, hn2 = ik2(a0, hn, L_ua, L_fa, sign=arm_sign[i]); arms.append((a0, el, hn2))
        def draw_arm(i):
            a0, el, hn2 = arms[i]; col = pal['shirt'] if i else dk(pal['shirt'], .8)
            limb(cv, [a0, el, hn2], 20 * sc, col); cv.drawCircle(hn2[0], hn2[1], 11 * sc, P(pal['skin'])); cv.drawCircle(hn2[0], hn2[1], 11 * sc, P(dk(pal['skin']), style='s', w=2.5))
        if prop_behind: prop_behind(cv)
        draw_arm(0)
        # torso
        pth = skia.Path(); pth.moveTo(hx, hy); pth.lineTo(*sh)
        cv.drawPath(pth, P(dk(pal['shirt']), style='s', w=52 * sc + 7, cap='r')); cv.drawPath(pth, P(pal['shirt'], style='s', w=52 * sc, cap='r'))
        pth2 = skia.Path(); pth2.moveTo(hx, hy); pth2.lineTo(hx + (sh[0] - hx) * .3, hy + (sh[1] - hy) * .3)
        cv.drawPath(pth2, P(pal['pants'], style='s', w=52 * sc, cap='r'))
        if pal.get('belt'): cv.drawPath(pth2, P(pal['belt'], style='s', w=8 * sc))
        # brillo de borde (luz de luna)
        cv.drawPath(pth, P('#ffffff', 45, style='s', w=14 * sc, cap='r'))
        s._clothes(cv, hip, sh, th, sc, t)
        # cuello + cabeza
        cv.drawCircle(sh[0] + 4 * sc * math.sin(hd), sh[1] - 8 * sc, 12 * sc, P(pal['skin']))
        s._head(cv, hc, HR, hd, face, brow, mouth, eyes_closed, sc, t)
        draw_arm(1)
        if extra: extra(cv, sh, hc, hd, sc)
        cv.restore()
        return dict(sh=sh, hc=hc, hands=[a[2] for a in arms], feet=[l[1] for l in legs])

    def _clothes(s, cv, hip, sh, th, sc, t):
        pal = PAL[s.kind]
        if s.kind == 'wife':   # bufanda
            sx, sy = sh[0] - 4 * sc, sh[1] + 2 * sc
            cv.drawOval(skia.Rect.MakeXYWH(sx - 24 * sc, sy - 11 * sc, 52 * sc, 24 * sc), P('#ffd166'))
            pth = skia.Path(); pth.moveTo(sx - 12 * sc, sy + 4 * sc)
            w = math.sin(t * 5.5) * 8 * sc
            pth.cubicTo(sx - 50 * sc, sy + 18 * sc + w, sx - 80 * sc, sy + 8 * sc - w, sx - 112 * sc, sy + 28 * sc + w * 1.2)
            cv.drawPath(pth, P('#ffd166', style='s', w=14 * sc, cap='r')); cv.drawPath(pth, P('#fff2c4', 150, style='s', w=4 * sc, cap='r'))
        if s.kind == 'hubby':  # tirantes + bolsillo
            cv.drawLine(sh[0] - 14 * sc, sh[1] + 6 * sc, hip[0] - 4 * sc, hip[1] - 14 * sc, P('#f0a020', style='s', w=7 * sc, cap='r'))
            cv.drawLine(sh[0] + 14 * sc, sh[1] + 6 * sc, hip[0] + 8 * sc, hip[1] - 14 * sc, P('#f0a020', style='s', w=7 * sc, cap='r'))
        if s.kind == 'tycoon':
            cv.drawLine(sh[0], sh[1] + 10 * sc, hip[0], hip[1] - 20 * sc, P('#e8e8f0', style='s', w=14 * sc, cap='r'))
            cv.drawLine(sh[0], sh[1] + 14 * sc, sh[0] + 3 * sc, sh[1] + 52 * sc, P('#e1b12c', style='s', w=7 * sc, cap='r'))
            for j in range(3): cv.drawCircle(sh[0] + 14 * sc, sh[1] + (34 + j * 22) * sc, 3.6 * sc, P('#ffd24a'))

    def _head(s, cv, hc, HR, hd, face, brow, mouth, eyes_closed, sc, t):
        pal = PAL[s.kind]; x, y = hc
        cv.save(); cv.translate(x, y); cv.rotate(math.degrees(hd))
        if s.kind == 'wife':      # pelo detrás + moño
            cv.drawCircle(-HR * .55, -HR * .75, HR * .52, P('#3a1030')); cv.drawCircle(-HR * .55, -HR * .75, HR * .52, P('#ff7ab2', 100, style='s', w=3))
            cv.drawCircle(-HR * .62, -HR * .12, HR * .9, P('#3a1030'))
        cv.drawCircle(0, 0, HR, P(pal['skin'])); cv.drawCircle(0, 0, HR, P(dk(pal['skin'], .6), style='s', w=3.5))
        cv.drawCircle(0, 0, HR, P('#ffffff', 60, style='s', w=5, blur=2))
        if s.kind == 'wife':      # flequillo + cinta
            pth = skia.Path(); pth.addArc(skia.Rect.MakeXYWH(-HR, -HR, 2 * HR, 2 * HR), 180, 190)
            pth.lineTo(HR * .05, -HR * .15); pth.quadTo(-HR * .1, -HR * .55, -HR * .55, -HR * .1); pth.close()
            cv.drawPath(pth, P('#3a1030')); cv.drawPath(pth, P('#ff7ab2', 120, style='s', w=2.5))
            cv.drawArc(skia.Rect.MakeXYWH(-HR * .98, -HR * .98, HR * 1.96, HR * 1.96), 205, 65, False, P('#ff3d81', style='s', w=9 * sc))
        if s.kind == 'hubby':     # casco con linterna
            pth = skia.Path(); pth.addArc(skia.Rect.MakeXYWH(-HR * 1.08, -HR * 1.12, HR * 2.16, HR * 2.1), 172, 196); pth.close()
            cv.drawPath(pth, P('#ffc61a')); cv.drawPath(pth, P('#a86d00', style='s', w=3.5)); cv.drawPath(pth, P('#ffffff', 60, style='s', w=5, blur=2))
            cv.drawRoundRect(skia.Rect.MakeXYWH(-HR * 1.2, -HR * .2, HR * 2.4, 11 * sc), 5, 5, P('#ffb000')); cv.drawRoundRect(skia.Rect.MakeXYWH(-HR * 1.2, -HR * .2, HR * 2.4, 11 * sc), 5, 5, P('#a86d00', style='s', w=2.5))
            cv.drawLine(-HR * .05, -HR * 1.1, -HR * .05, -HR * .2, P('#d99a00', style='s', w=4))
            cv.drawCircle(HR * .98 * face, -HR * .06, 10 * sc, P('#fff6c0')); cv.drawCircle(HR * .98 * face, -HR * .06, 10 * sc, P('#8a6200', style='s', w=2.5))
        if s.kind == 'tycoon':
            cv.drawRoundRect(skia.Rect.MakeXYWH(-HR * 1.25, -HR * .98, HR * 2.5, 12), 6, 6, P('#121218'));
            cv.drawRoundRect(skia.Rect.MakeXYWH(-HR * .78, -HR * 2.05, HR * 1.56, HR * 1.15), 8, 8, P('#121218'))
            cv.drawRect(skia.Rect.MakeXYWH(-HR * .78, -HR * 1.25, HR * 1.56, 12), P('#8e2bd6')); cv.drawRoundRect(skia.Rect.MakeXYWH(-HR * .78, -HR * 2.05, HR * 1.56, HR * 1.15), 8, 8, P('#ffffff', 50, style='s', w=3))
        # ojos
        ex = HR * .42 * face; ey = -HR * .06
        for dxe in (ex, ex - HR * .52 * face):
            if eyes_closed: cv.drawArc(skia.Rect.MakeXYWH(dxe - 8 * sc, ey - 4 * sc, 16 * sc, 12 * sc), 0, 180, False, P('#16101a', style='s', w=3.2, cap='r'))
            else:
                cv.drawOval(skia.Rect.MakeXYWH(dxe - 8 * sc, ey - 11 * sc, 16 * sc, 22 * sc), P('#ffffff')); cv.drawOval(skia.Rect.MakeXYWH(dxe - 5 * sc + 3 * face, ey - 8 * sc, 11 * sc, 16 * sc), P('#1a1226'))
                cv.drawCircle(dxe + 1 * face, ey - 5 * sc, 2.6 * sc, P('#ffffff'))
            by = ey - 18 * sc
            cv.drawLine(dxe - 10 * sc, by - brow * 7 * sc * (1 if dxe == ex else -1) * -1 * face * -1, dxe + 10 * sc, by + brow * 7 * sc * (1 if dxe == ex else -1) * -1 * face * -1, P('#2a1210', style='s', w=4.2, cap='r')) if abs(brow) > .01 else \
                cv.drawLine(dxe - 10 * sc, by, dxe + 10 * sc, by, P('#2a1210', style='s', w=4.2, cap='r'))
        # boca
        mx, my = HR * .08 * face, HR * .52
        if mouth > 0.05: cv.drawOval(skia.Rect.MakeXYWH(mx - 9 * sc, my - 5 * sc, 18 * sc, 22 * sc * mouth), P('#4a0f1c'));
        elif mouth < -0.05: cv.drawArc(skia.Rect.MakeXYWH(mx - 11 * sc, my, 22 * sc, 14 * sc), 180, 180, False, P('#4a0f1c', style='s', w=3.5, cap='r'))
        else: cv.drawLine(mx - 9 * sc, my + 3, mx + 9 * sc, my + 3, P('#4a0f1c', style='s', w=3.5, cap='r'))
        if s.kind == 'wife': cv.drawCircle(HR * .55 * face, HR * .34, 8 * sc, P('#ff6b8a', 90))
        if s.kind == 'tycoon':
            cv.drawCircle(ex, ey, 17 * sc, P('#ffd24a', style='s', w=3)); cv.drawLine(ex, ey + 17 * sc, ex + 6 * sc, ey + 60 * sc, P('#ffd24a', 180, style='s', w=1.6))
        cv.restore()

PAL = {
    'wife': dict(skin='#e8a47e', shirt='#ff4f8b', pants='#2b2f6b', boot='#2a1236', belt='#ffd166'),
    'hubby': dict(skin='#d99467', shirt='#19d3c5', pants='#2c4a8c', boot='#3a2410', belt='#f0a020'),
    'tycoon': dict(skin='#f0c9a8', shirt='#17151f', pants='#17151f', boot='#050507'),
}
WIFE, HUBBY, TYC = Person('wife'), Person('hubby'), Person('tycoon')

# ───────────────────────── efectos ─────────────────────────
def burst(cv, t, te, x, y, n, vmin, vmax, life, col, size=(2, 5), g=900, add=True, seed=0, spread=(0, 360), blur=None):
    dt = t - te
    if dt < 0 or dt > life: return
    r = random.Random(seed)
    for i in range(n):
        ang = math.radians(r.uniform(*spread)); v = r.uniform(vmin, vmax); sz = r.uniform(*size)
        px = x + math.cos(ang) * v * dt; py = y + math.sin(ang) * v * dt + .5 * g * dt * dt
        a = int(255 * (1 - dt / life) ** 1.4)
        cv.drawCircle(px, py, sz * (1 - .3 * dt / life), P(col, a, blend='add' if add else None, blur=blur))
def dust(cv, t, te, x, y, n=9, life=1.0, seed=0, spread=(190, 350), size=26):
    dt = t - te
    if dt < 0 or dt > life: return
    r = random.Random(seed)
    for i in range(n):
        ang = math.radians(r.uniform(*spread)); v = r.uniform(60, 190); k = dt / life
        px, py = x + math.cos(ang) * v * dt * .9, y + math.sin(ang) * v * dt * .5 - 20 * k
        cv.drawCircle(px, py, size * (.6 + 1.3 * k) * r.uniform(.7, 1.1), P('#b99a7a', int(120 * (1 - k) ** 1.5), blur=10))
def shake_amp(t):
    ev = [(rk[3] + FALL_T, 15) for rk in ROCKS[1:]] + [(T_GOLD, 30), (T_GOLD + .1, 18), (32.4, 8)] + [(ROLL_T0 + 1.2 + i * .75, 14) for i in range(5)]
    sx = sy = rot = 0.
    for te, A in ev:
        dt = t - te
        if 0 <= dt < .8:
            e = math.exp(-5 * dt); sx += A * e * math.sin(dt * 70); sy += A * .8 * e * math.cos(dt * 58); rot += A * .0009 * e * math.sin(dt * 40)
    return sx, sy, rot

# ───────────────────────── piedras ─────────────────────────
def rock_shape(seed, r):
    rn = random.Random(seed * 17); n = 10; pts = []
    for i in range(n):
        a = 2 * math.pi * i / n; k = r * rn.uniform(.88, 1.06); pts.append((math.cos(a) * k, math.sin(a) * k))
    pth = skia.Path(); pth.moveTo(*pts[0]); [pth.lineTo(*q) for q in pts[1:]]; pth.close(); return pth
_ROCKSHAPES = {}
def draw_rock(cv, i, cx, cy, rot, label_a=255, flash=0., squash=(1, 1), label_rot=None):
    lab, r, _, _, seed = ROCKS[i]
    sh = _ROCKSHAPES.setdefault(i, rock_shape(seed, r))
    cv.save(); cv.translate(cx, cy); cv.scale(*squash); cv.rotate(math.degrees(rot))
    cv.drawPath(sh, P('#000', shader=rad(-r * .35, -r * .4, r * 1.5, ['#aeb4c9', '#6a7088', '#2f3347', '#1a1c2a'], [0, .35, .8, 1])))
    cv.drawPath(sh, P('#d6dcff', 150, style='s', w=3.5));
    rn = random.Random(seed * 5)
    for _ in range(3):  # grietas
        a = rn.uniform(0, 6.28); l = rn.uniform(.35, .7) * r; x0, y0 = math.cos(a) * r * .15, math.sin(a) * r * .15
        pth = skia.Path(); pth.moveTo(x0, y0)
        for j in range(3): x0 += math.cos(a + rn.uniform(-.7, .7)) * l / 3; y0 += math.sin(a + rn.uniform(-.7, .7)) * l / 3; pth.lineTo(x0, y0)
        cv.drawPath(pth, P('#10121c', 200, style='s', w=2.6, cap='r'))
    if flash > 0: cv.drawPath(sh, P('#ffffff', int(190 * flash), blend='add'))
    cv.restore()
    # etiqueta
    cv.save(); cv.translate(cx, cy)
    if label_rot is not None: cv.rotate(math.degrees(label_rot))
    f = r * .34 if len(lab) < 9 else r * .235
    text(cv, lab, 0, f * .35, f, '#0a0b12', TF_B, a=int(label_a * .8), spacing=1.5, blur=3)
    text(cv, lab, 0, f * .35, f, '#f1f4ff', TF_B, a=label_a, spacing=1.5)
    cv.restore()

def rock_state(i, t):
    """devuelve (cx, cy, rot, flash, squash, visible)"""
    lab, r, s, tl, seed = ROCKS[i]
    fin = rock_final(i)
    if t >= ROLL_T0 + 1.1 + i * .75 - .75:                       # rodando hacia el pozo
        t0 = ROLL_T0 + i * .75
        # fase 1: rueda por la ladera hacia el pozo; fase 2: cae al pozo; fase 3: reposa
        k1 = clamp((t - t0) / 1.1)
        edge = np.array([SH_R + 32, SURF - r + 4])
        if t < t0: pass
        else:
            if k1 < 1:
                p = fin + (edge - fin) * ein(k1) ** .9; return p[0], p[1], -(k1 ** 1.6) * 9, 0, (1, 1), True
            dt = t - (t0 + 1.1); st = rock_stack(i)
            g = 2400.; x = lerp(edge[0], st[0], eout(clamp(dt / .55))); y = edge[1] + .5 * g * dt * dt
            if y >= st[1] - 0 and dt > .05:
                bt = dt - math.sqrt(2 * (st[1] - edge[1]) / g)
                if bt < 0: bt = 0
                y = st[1] - abs(math.sin(bt * 12)) * 26 * math.exp(-bt * 6); y = min(y, st[1]);
                return st[0], y, -9 - bt * 0, clamp(1 - bt * 4) * .5, (1 + .08 * math.exp(-bt * 14), 1 - .1 * math.exp(-bt * 14)), True
            return x, min(y, st[1]), -9 - dt * 4, 0, (1, 1), True
    if t < tl - FALL_T: return fin[0], fin[1], 0, 0, (1, 1), False
    if t < tl:
        k = (t - (tl - FALL_T)) / FALL_T; k2 = ein(k)
        start = np.array([fin[0] + 380, -260.]); p = start + (fin - start) * k2
        return p[0], p[1], (1 - k2) * 9, 0, (1, 1), True
    dt = t - tl; sq = math.exp(-dt * 12) * math.cos(dt * 40)
    return fin[0], fin[1], 0, clamp(1 - dt * 5), (1 + .12 * sq, 1 - .14 * sq), True

# ───────────────────────── personajes: animaciones ─────────────────────────
def strain(t):
    # esfuerzo de ella: crece con cada roca; sacudida al aterrizar
    n = sum(1 for r in ROCKS if r[3] + FALL_T <= t)
    base = 2 + n * 1.6 if t < 33 else 0
    jolt = 0
    for r in ROCKS[1:]:
        dt = t - (r[3] + FALL_T)
        if 0 <= dt < .7: jolt += 18 * math.exp(-5 * dt) * math.cos(dt * 30)
    return base, jolt

def draw_wife(cv, t, bubble_no=None):
    hold = t < 31.45
    x0 = 300.
    if hold:
        base, jolt = strain(t)
        tr = math.sin(t * 24) * base * .55
        pole_tip = (535 - jolt * .8, 738 + jolt * .15 + tr * .3)
        hands = [(418 + tr - jolt * .4, 706 + tr * .3), (452 + tr - jolt * .4, 716 + tr * .3)]
        feet = [(205, SURF - 2), (378 + jolt * .15, SURF - 2)]
        hip = (275 - jolt * .45, 664 + abs(jolt) * .15); lean = 44 + base * .35 - jolt * .12
        def prop(cv_):
            pole(cv_, (hands[0][0] - 110, hands[0][1] - 36), pole_tip)
        r = WIFE.draw(cv, hip, lean, hands, feet, sc=1.0, face=1, head_tilt=4, brow=.9, mouth=-0.0 if base < 6 else 0.55 * (.5 + .5 * math.sin(t * 7)), prop_behind=None, arm_sign=(-1, -1), t=t,
                      extra=lambda c, sh, hc, hd, sc: sweat(c, hc, t, base))
        pole(cv, (hands[0][0] - 110, hands[0][1] - 36), pole_tip);
        for hh in r['hands']: cv.drawCircle(hh[0], hh[1], 11, P(PAL['wife']['skin'])); cv.drawCircle(hh[0], hh[1], 11, P(dk(PAL['wife']['skin']), style='s', w=2.5))
        return r
    # tras soltar la barra: abraza
    return None

def pole(cv, a, b, w=15):
    cv.drawLine(a[0], a[1], b[0], b[1], P('#3a1f08', style='s', w=w + 6, cap='r')); cv.drawLine(a[0], a[1], b[0], b[1], P('#c9772f', style='s', w=w, cap='r'))
    cv.drawLine(a[0], a[1] - 3, b[0], b[1] - 3, P('#ffd29a', 120, style='s', w=3.2, cap='r'))
def sweat(cv, hc, t, base):
    for i in range(3):
        k = ((t * .9 + i * .33) % 1); a = int(200 * (1 - k)) if base > 5 else 0
        if a: cv.drawOval(skia.Rect.MakeXYWH(hc[0] - 38 + i * 16, hc[1] - 22 + k * 56, 7, 12), P('#bfe9ff', a))

# marido
def hubby_pose(t):
    """devuelve dict con posición del frente del túnel y pose del marido"""
    tend = T_GOLD
    xend = 700 + 262 * clamp(t / tend) ** 1.0
    if t >= tend: xend = 962
    return xend

def draw_hubby_dig(cv, t):
    xend = hubby_pose(t); T = 1.25; ph = (t % T) / T
    # fases: preparar (0-.52), golpe (.52-.62), rebote (.62-.8), reposo
    if ph < .52: k = eio(ph / .52); ang = lerp(-12, -118, k)
    elif ph < .6: k = ein((ph - .52) / .08); ang = lerp(-118, 6, k)
    else: k = eout((ph - .6) / .4); ang = lerp(6, -12, k)
    x_h = xend - 188 + (8 if .52 < ph < .65 else 0)
    hipy = FLOOR - 160 + 6 * math.sin(ph * 6.28)
    lean = 14 + (14 if .52 < ph < .65 else 0) - (8 if ph < .3 else 0)
    th = math.radians(ang); grip = (x_h + 78 + 20 * math.cos(th + .3), hipy - 108 + 22 * math.sin(th + .3))
    dirv = (math.cos(th), math.sin(th)); h1 = grip; h2 = (grip[0] - dirv[0] * 44, grip[1] - dirv[1] * 44)
    head = (grip[0] + dirv[0] * 100, grip[1] + dirv[1] * 100)
    # picota (detrás de los brazos delanteros)
    def pick(cv_):
        a = (grip[0] - dirv[0] * 70, grip[1] - dirv[1] * 70)
        cv_.drawLine(a[0], a[1], head[0], head[1], P('#2a1708', style='s', w=17, cap='r')); cv_.drawLine(a[0], a[1], head[0], head[1], P('#b57530', style='s', w=11, cap='r'))
        nrm = (-dirv[1], dirv[0]); p = skia.Path(); p.moveTo(head[0] + nrm[0] * 52 - dirv[0] * 10, head[1] + nrm[1] * 52 - dirv[1] * 10)
        p.quadTo(head[0] + dirv[0] * 30, head[1] + dirv[1] * 30, head[0] - nrm[0] * 52 - dirv[0] * 10, head[1] - nrm[1] * 52 - dirv[1] * 10)
        cv_.drawPath(p, P('#e9eef8', style='s', w=12, cap='r')); cv_.drawPath(p, P('#8d99b8', style='s', w=6, cap='r'))
    feet = [(x_h - 44, FLOOR - 2), (x_h + 46, FLOOR - 2)]
    hip = (x_h, hipy)
    strike = .52 < ph < .66
    # luz de la linterna
    lamp = (x_h + 82, hipy - 218)
    cv.save(); beam = skia.Path(); beam.moveTo(*lamp); beam.lineTo(xend + 70, lamp[1] - 150); beam.lineTo(xend + 70, lamp[1] + 360); beam.close()
    cv.drawPath(beam, P('#000', blend='add', shader=lin(lamp[0], 0, xend + 70, 0, [('#ffe9a0', 120), ('#ffe9a0', 18)]))); cv.restore()
    HUBBY.draw(cv, hip, lean, [h2, h1], feet, sc=.86, face=1, head_tilt=-4 if not strike else 6, brow=.8, mouth=0.4 if strike else -.0, arm_sign=(-1, -1), t=t, prop_behind=None)
    pick(cv)
    cv.drawCircle(h1[0], h1[1], 10, P(PAL['hubby']['skin'])); cv.drawCircle(h2[0], h2[1], 10, P(PAL['hubby']['skin']))
    glow(cv, lamp[0] + 20, lamp[1], 70, '#ffe9a0', 150)
    # impacto de la picota
    if ph >= .6:
        te = t - (ph - .6) * T
        burst(cv, t, te, head[0] + 20, head[1] + 10, 14, 120, 420, .55, '#ffcc66', size=(2, 4.5), g=1200, seed=int(t / T), spread=(-150, 60))
        burst(cv, t, te, head[0] + 24, head[1] + 16, 8, 40, 200, .5, '#b08a5a', size=(3, 7), g=1400, add=False, seed=int(t / T) + 99, spread=(-120, 40))
    return dict(xend=xend, hip=hip, hx=x_h)

# ───────────────────────── escena ─────────────────────────
BG = None
def draw_tunnel(cv, t, xend):
    pth = skia.Path(); pth.moveTo(SH_L, CEIL); pth.lineTo(xend - 60, CEIL); pth.quadTo(xend + 20, CEIL, xend + 20, (CEIL + FLOOR) / 2); pth.quadTo(xend + 20, FLOOR, xend - 60, FLOOR); pth.lineTo(SH_L, FLOOR); pth.close()
    cv.drawPath(pth, P('#000', shader=lin(0, CEIL, 0, FLOOR, ['#0a0603', '#150c06', '#241408'])))
    cv.drawPath(pth, P('#2b190b', style='s', w=6))
    cv.save(); cv.clipPath(pth, doAntiAlias=True)
    cv.drawRect(skia.Rect.MakeLTRB(SH_L, FLOOR - 8, xend + 40, FLOOR + 4), P('#3a210f'))
    for j in range(5): cv.drawLine(SH_L + 40 + j * 130 + (j % 2) * 20, CEIL + 12, SH_L + 40 + j * 130 + (j % 2) * 20, FLOOR - 4, P('#000', 40, style='s', w=3))
    cv.restore()

def draw_shaft_extras(cv, t):
    pass

def draw_gold(cv, t, revealed):
    gx, gy = GOLD
    pulse = .75 + .25 * math.sin(t * 3.2)
    if not revealed:
        glow(cv, gx, gy, 130, '#ffb52e', int(100 * pulse)); glow(cv, gx, gy, 52, '#fff1a8', int(140 * pulse))
    nug(cv, gx, gy, 1.0, pulse)
def nug(cv, x, y, s, pulse=1):
    cv.save(); cv.translate(x, y); cv.scale(s, s)
    p = skia.Path(); pts = [(-34, 6), (-20, -22), (6, -30), (30, -14), (38, 12), (14, 26), (-16, 24)]
    p.moveTo(*pts[0]); [p.lineTo(*q) for q in pts[1:]]; p.close()
    cv.drawPath(p, P('#000', shader=lin(-34, -30, 36, 26, ['#fff5b8', '#ffc928', '#e08f0a'], [0, .5, 1]))); cv.drawPath(p, P('#8a4f00', style='s', w=3))
    cv.drawLine(-10, -18, 6, 4, P('#fff', 160, style='s', w=3, cap='r')); cv.drawLine(8, -22, 22, -4, P('#fff', 120, style='s', w=2.2, cap='r'))
    cv.restore()

def draw_car(cv, t):
    # llega 12.2-13.6, se queda, se va 22.3-23.6
    if t < 12.0 or t > 24.0: return None
    if t < 13.6: x = lerp(-700, -200, eout((t - 12.0) / 1.6))
    elif t < 22.3: x = -200
    else: x = lerp(-200, -800, ein((t - 22.3) / 1.4))
    y = SURF
    cv.save(); cv.translate(x, y)
    # haz de faros
    on = t < 23.4
    if on:
        b = skia.Path(); b.moveTo(250, -52); b.lineTo(930, -190); b.lineTo(930, 40); b.lineTo(250, -20); b.close()
        cv.drawPath(b, P('#000', blend='add', shader=lin(250, 0, 930, 0, [('#fff1b8', 150), ('#fff1b8', 0)])))
    # carrocería
    body = skia.Path(); body.moveTo(-20, -30); body.lineTo(-10, -92); body.quadTo(40, -112, 120, -118); body.lineTo(210, -118); body.quadTo(250, -112, 280, -86); body.lineTo(330, -78); body.quadTo(352, -70, 352, -40); body.lineTo(352, -18); body.lineTo(-20, -18); body.close()
    cv.drawPath(body, P('#000', shader=lin(0, -120, 0, -18, ['#2a2d45', '#0c0d18', '#05050a']))); cv.drawPath(body, P('#8fa0ff', 120, style='s', w=3))
    win = skia.Path(); win.moveTo(14, -92); win.quadTo(50, -106, 112, -110); win.lineTo(206, -110); win.quadTo(236, -104, 256, -86); win.lineTo(14, -86); win.close()
    cv.drawPath(win, P('#1c2a55')); cv.drawLine(130, -110, 130, -86, P('#0a0d1e', style='s', w=5))
    cv.drawLine(-6, -52, 340, -52, P('#e1b12c', 180, style='s', w=3))
    for wx in (58, 282):
        cv.drawCircle(wx, -14, 33, P('#0a0a0e')); cv.drawCircle(wx, -14, 20, P('#c9ced9')); cv.drawCircle(wx, -14, 8, P('#666b7a'))
        cv.save(); cv.translate(wx, -14); cv.rotate(t * 500 if (12 < t < 13.7 or t > 22.3) else 0)
        for k in range(5): cv.drawLine(0, 0, 17, 0, P('#7a8196', style='s', w=4)); cv.rotate(72)
        cv.restore()
    if on: cv.drawCircle(348, -52, 12, P('#fffbe0')); glow(cv, 348, -52, 60, '#fff1b8', 200)
    cv.restore()
    return x

def bubble(cv, cx, cy, tail, s, k, col='#ffd24a', size=40, maxw=0):
    """cartel con efecto máquina de escribir; k = progreso 0..1 de aparición"""
    if k <= 0: return
    w = tw(s, size) + 70; h = size * 1.9; sc = eback(clamp(k * 3)) * (1 if k > .02 else 0)
    cx = max(cx, w / 2 + 24); cx = min(cx, 880 - w / 2) if w < 800 else cx
    cv.save(); cv.translate(cx, cy); cv.scale(sc, sc)
    rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), h / 2, h / 2)
    p = skia.Path(); p.addRRect(rr); p.moveTo(tail[0] - cx - 10 - 40, h / 2 - 3); p.lineTo(tail[0] - cx, tail[1] - cy); p.lineTo(tail[0] - cx + 4 - 12, h / 2 - 3); p.close()
    cv.drawPath(p, P(col, 140, style='s', w=9, blur=8)); cv.drawPath(p, P('#0b0e24', 235)); cv.drawPath(p, P(col, style='s', w=4, cap='r'))
    n = int(len(s) * clamp((k - .08) / .8)); text(cv, s[:n], -w / 2 + 35, size * .36, size, '#ffffff', TF_B, align='l')
    cv.restore()

def name_tag(cv, x, y, s, col, a):
    if a <= 0: return
    text(cv, s, x, y, 40, col, TF_B, a=int(a * 200), blur=10, spacing=4); text(cv, s, x, y, 40, '#ffffff', TF_B, a=int(a * 255), spacing=4)

def render_scene(cv, t):
    global BG
    cv.drawImage(BG, 0, 0)
    xend = hubby_pose(t)
    revealed = t >= T_GOLD
    # pepita enterrada
    if t < T_GOLD + .05: draw_gold(cv, t, False)
    # túnel + marido
    draw_tunnel(cv, t, xend)
    if not (t >= T_GOLD): pass
    carried = None
    # --- escena subterránea ---
    if t < T_GOLD:
        draw_hubby_dig(cv, t)
    else:
        carried = hubby_late(cv, t)
    # --- superficie ---
    carx = draw_car(cv, t)
    # tycoon
    if 13.5 < t < 23.2:
        tycoon(cv, t)
    # rocas
    wife_r = None
    # esposa (antes que rocas para que la barra quede por encima)
    if t < 31.45: wife_r = draw_wife(cv, t)
    else: late_surface(cv, t)
    for i in range(5):
        cx, cy, rot, fl, sq, vis = rock_state(i, t)
        if vis:
            la = 255
            draw_rock(cv, i, cx, cy, rot, label_a=la, flash=fl, squash=sq, label_rot=rot if (rot != 0 and t < ROCKS[i][3] + .02) else (rot * .2 if t > ROLL_T0 else 0))
    if t < 31.9: pass
    # polvo / impactos
    for i in range(1, 5):
        te = ROCKS[i][3] + FALL_T; f = rock_final(i)
        dust(cv, t, te, f[0], f[1] + 40, 8, 1.0, seed=i)
        burst(cv, t, te, f[0], f[1], 10, 90, 300, .6, '#e6ebff', size=(2, 4), g=600, seed=i + 20)
        # anillo de impacto
        dt = t - te
        if 0 <= dt < .5: cv.drawCircle(f[0], f[1], 70 + dt * 520, P('#c9d4ff', int(160 * (1 - dt / .5)), style='s', w=6 * (1 - dt / .5) + 1))
    for i in range(5):
        te = ROLL_T0 + i * .75 + 1.1 + math.sqrt(2 * (rock_stack(i)[1] - (SURF - ROCKS[i][1] + 4)) / 2400.)
        dust(cv, t, te, rock_stack(i)[0], rock_stack(i)[1] + 30, 9, 1.0, seed=i + 40, spread=(200, 340), size=22)
    # momentos de gloria
    glory(cv, t)
    # partículas ambientales (luciérnagas)
    for i in range(16):
        r = random.Random(900 + i); x = (r.uniform(0, W) + t * r.uniform(-12, 12)) % W; y = (r.uniform(200, 760) + math.sin(t * .7 + i) * 26)
        glow(cv, x, y, 14, '#9ff7e6' if i % 3 else '#ffe9a0', int(110 * (.5 + .5 * math.sin(t * 1.3 + i * 2))))
    # etiquetas de nombre
    name_tag(cv, 280, 470, "ESPOSA", '#ff7ab2', sstep(.3, .7, t) * (1 - sstep(2.6, 3.2, t)))
    name_tag(cv, xend - 110, 1030, "ESPOSO", '#ffd24a', sstep(.5, .9, t) * (1 - sstep(2.8, 3.4, t)))

def tycoon(cv, t):
    x0 = 120.; k = sstep(13.4, 14.2, t); k2 = 1 - sstep(22.0, 22.9, t)
    off = 0 if t < 22.0 else -(t - 22.0) * 260
    sw = math.sin(t * 2.2) * 2
    gest = 0
    if 17.0 < t < 20.0: gest = math.sin((t - 17) * 9) * .5 + .5
    a = k * k2
    if a <= 0: return
    # sale del coche: del maletero hacia adelante
    hip = (x0 + off, SURF - 160 - 2 * math.sin(t * 3))
    feet = [(hip[0] - 22, SURF - 2), (hip[0] + 24, SURF - 2)]
    bag = (hip[0] + 62, hip[1] + 40)
    hands = [(hip[0] + 36, hip[1] - 70 + gest * 30), bag]
    cv.saveLayerAlpha(None, int(255 * a))
    TYC.draw(cv, hip, -2, hands, feet, sc=1.0, face=1, brow=-.6, mouth=-.8, arm_sign=(-1, -1), t=t)
    # bolsa de dinero
    cv.drawOval(skia.Rect.MakeXYWH(bag[0] - 28, bag[1] - 8, 56, 62), P('#2fd67a')); cv.drawOval(skia.Rect.MakeXYWH(bag[0] - 28, bag[1] - 8, 56, 62), P('#0b6b3a', style='s', w=3.5))
    text(cv, "$", bag[0], bag[1] + 38, 36, '#eaffef', TF_B); glow(cv, bag[0], bag[1] + 20, 56, '#2fd67a', 60)
    cv.restore()
    # globos de diálogo
    if 14.3 < t < 17.1: bubble(cv, 420, 430, (hip[0] + 4, hip[1] - 268), "ESTÁ CAVANDO SU PROPIA TUMBA.", (t - 14.3) / 1.6, col='#ff6b81', size=34)
    if 17.1 <= t < 20.0: bubble(cv, 420, 430, (hip[0] + 4, hip[1] - 268), "DÉJALO. YO TENGO UNA MANSIÓN.", (t - 17.1) / 1.4, col='#ff6b81', size=34)
    if 20.0 <= t < 22.0:
        bubble(cv, 410, 400, (330, 560), "NO.", (t - 20.0) / .5, col='#ffd24a', size=58)

def glory(cv, t):
    if t < T_GOLD - .2: return
    dt = t - T_GOLD
    gx, gy = GOLD
    if dt > -.2:
        # destello
        if 0 <= dt < 1.8:
            k = dt / 1.8
            glow(cv, gx, gy, 520 * (1 - k * .4) , '#ffd34a', int(210 * (1 - k)))
            for j in range(14):
                a = j * 2 * math.pi / 14 + .2; l = 520 * eout(clamp(dt / .6)) * (1 - k * .5)
                cv.drawLine(gx, gy, gx + math.cos(a) * l, gy + math.sin(a) * l, P('#fff2b0', int(170 * (1 - k)), blend='add', style='s', w=6 * (1 - k) + 1, cap='r', blur=2))
            cv.drawCircle(gx, gy, 40 + 700 * eout(clamp(dt / 1.0)), P('#fff6c8', int(220 * (1 - clamp(dt / 1.0))), style='s', w=10 * (1 - clamp(dt / 1.0)) + 1, blend='add'))
            burst(cv, t, T_GOLD, gx, gy, 70, 100, 700, 1.7, '#ffd34a', size=(2, 6), g=700, seed=3)
            cv.drawRect(skia.Rect.MakeWH(W, H), P('#ffffff', int(150 * math.exp(-dt * 9)), blend='add'))

def hubby_late(cv, t):
    """26 → 31.8: recoge el oro, sube la escalera"""
    xend = 962; gx, gy = GOLD
    T0 = T_GOLD
    # trayecto: de cavar -> mirar oro -> recoger -> volver al pozo -> escalar
    x_dig = xend - 188
    if t < 27.0:   # se protege los ojos, luego se acerca
        k = eio((t - T0) / 1.0); x = x_dig + 20 * k; hands = [(x + 70, FLOOR - 270), (x + 90, FLOOR - 270 + 10)] if t < T0 + .8 else [(x + 100, FLOOR - 120), (x + 120, FLOOR - 100)]
        feet = [(x - 44, FLOOR - 2), (x + 46, FLOOR - 2)]
        pk = False; hold = False
        HUBBY.draw(cv, (x, FLOOR - 150), 8, hands, feet, sc=.86, face=1, brow=-.5, mouth=.8, arm_sign=(-1, -1), eyes_closed=t < T0 + .6, t=t)
        draw_pick_dropped(cv, t, min(1, (t - T0) / .8)); lamp(cv, x, FLOOR - 150 - 210, xend)
        if t < T0 + .7: pass
        else: nug(cv, gx, gy, 1.0, 1)
        return
    if t < 28.4:   # recoge
        k = eio((t - 27.0) / 1.4); x = x_dig + 20; bend = 24 * math.sin(k * 3.14)
        hands = [(x + 100 + 20 * k, FLOOR - 120 + bend * 2), (x + 124, FLOOR - 98 + bend * 2)]
        hands = [(lerp(x + 100, x + 70, k), lerp(FLOOR - 130, FLOOR - 360, k)), (lerp(x + 130, x + 80, k), lerp(FLOOR - 100, FLOOR - 330, k))]
        feet = [(x - 44, FLOOR - 2), (x + 46, FLOOR - 2)]
        ngp = (lerp(gx, hands[0][0] + 8, k), lerp(gy, hands[0][1] - 10, k))
        HUBBY.draw(cv, (x, FLOOR - 150 + 14 * math.sin(k * 3.14)), 12 - 14 * k, hands, feet, sc=.86, face=1, brow=-.2, mouth=.6, arm_sign=(-1, -1), t=t)
        draw_pick_dropped(cv, t, 1); lamp(cv, x, FLOOR - 150 - 200, xend)
        nug(cv, ngp[0], ngp[1], 1 + .1 * k, 1); glow(cv, ngp[0], ngp[1], 120, '#ffd34a', 130)
        return
    if t < 29.9:   # corre hacia el pozo
        k = eio((t - 28.4) / 1.5); x = lerp(x_dig + 20, 470, k); wob = math.sin((t - 28.4) * 12)
        gp = (x + 56, FLOOR - 340 - abs(math.sin((t - 28.4) * 6)) * 12)
        feet = [(x - 30 + wob * 34, FLOOR - 2 - max(0, wob) * 10), (x + 30 - wob * 34, FLOOR - 2 - max(0, -wob) * 10)]
        HUBBY.draw(cv, (x, FLOOR - 150 - abs(wob) * 6), 6, [(gp[0] - 6, gp[1] + 4), (gp[0] + 14, gp[1] + 10)], feet, sc=.86, face=1, brow=-.4, mouth=.9, flip=False, arm_sign=(-1, -1), t=t)
        draw_pick_dropped(cv, t, 1); nug(cv, gp[0] + 4, gp[1] - 22, 1.0, 1); glow(cv, gp[0], gp[1] - 22, 130, '#ffd34a', 140)
        return
    if t < 31.6:  # trepa la escalera
        k = clamp((t - 29.9) / 1.7); ky = lerp(FLOOR - 150, SURF - 20, eio(k)); rung = (ky % 60) / 60
        x = 421
        hands = [(x + 18, ky - 150 - 20 * math.sin(k * 40)), (x + 18, ky - 190 - 20 * math.cos(k * 40))]
        feet = [(x + 14, ky + 140 - 24 * math.sin(k * 40)), (x + 14, ky + 140 - 24 * math.cos(k * 40))]
        hands = [(x + 18, ky - 130 + 22 * math.sin(k * 40)), (x + 18, ky - 130 - 22 * math.sin(k * 40))]
        feet = [(x + 10, ky + 150 - 20 * math.sin(k * 40)), (x + 10, ky + 150 + 20 * math.sin(k * 40))]
        gp = (x + 56, ky - 240)
        HUBBY.draw(cv, (x - 4, ky), 4, [(x + 40, ky - 40 + 18 * math.sin(k * 40)), (gp[0] - 10, gp[1] + 16)], [(x + 6, ky + 140 - 14 * math.sin(k * 40)), (x + 22, ky + 140 + 14 * math.sin(k * 40))], sc=.86, face=1, brow=-.3, mouth=.4, arm_sign=(-1, -1), t=t)
        nug(cv, gp[0] + 6, gp[1] - 20, 1.0, 1); glow(cv, gp[0], gp[1] - 20, 130, '#ffd34a', 150)
        draw_pick_dropped(cv, t, 1)
        return
    draw_pick_dropped(cv, t, 1)

def draw_pick_dropped(cv, t, k):
    x, y = 905, FLOOR - 24
    cv.save(); cv.translate(x, y); cv.rotate(-18)
    cv.drawLine(-60, 0, 60, 0, P('#2a1708', style='s', w=17, cap='r')); cv.drawLine(-60, 0, 60, 0, P('#b57530', style='s', w=11, cap='r'))
    p = skia.Path(); p.moveTo(62, -48); p.quadTo(90, 0, 62, 48); cv.drawPath(p, P('#e9eef8', style='s', w=12, cap='r')); cv.restore()
def lamp(cv, x, y, xend):
    glow(cv, x + 84, y, 80, '#ffe9a0', 130)

def late_surface(cv, t):
    """31.85 → fin: ella suelta la barra, él sale, abrazo, hearts"""
    ks = sstep(31.7, 32.5, t)   # él llega a la superficie
    xm = lerp(420, 330, eio((t - 31.8) / 1.0))
    # abrazo desde 32.6
    emb = sstep(32.4, 33.2, t)
    wife_x = 300; hub_x = lerp(430, 372, emb)
    # barra cae al pozo
    if t < 33.4:
        k = clamp((t - 31.45) / 1.5); tip = (535 + 20 * k, 738 + 600 * ein(k)); a = (430 - 60 * k, 690 + 700 * ein(k) * .9)
        a2 = (hub_x - 10 - 110 * k, 705 + 900 * ein(k) * .9)
        if t < 32.9: pole(cv, a2, (tip[0] + 8, tip[1]))
    wsc, hsc = 1.0, .86
    bob = math.sin(t * 2.3) * 3 * emb
    gp = (lerp(hub_x + 70, (wife_x + hub_x) / 2 + 22, emb), lerp(SURF - 330, SURF - 200, emb) + bob)
    # esposa
    hip = (wife_x, SURF - 168)
    feet = [(wife_x - 36, SURF - 2), (wife_x + 40, SURF - 2)]
    sh = (hip[0] + 18 * emb, hip[1] - 96)
    hands = [(hub_x + 6, hip[1] - 120 - bob * .5), (hub_x + 14, hip[1] - 70)]
    WIFE.draw(cv, hip, lerp(20, 8, emb), hands, feet, sc=1.0, face=1, brow=lerp(.7, -.4, emb), mouth=.7 * (1 - emb) + (-.9 * emb), eyes_closed=emb > .6, arm_sign=(-1, -1), t=t, head_tilt=-6 * emb)
    # esposo
    rise = eio((t - 31.6) / .6); hy = lerp(SURF - 20, SURF - 150, rise)
    hhip = (hub_x + 4, hy)
    fy = min(SURF - 2, hy + 146)
    hh = [(wife_x + 16, hhip[1] - 110), (wife_x - 6, hhip[1] - 70)]
    HUBBY.draw(cv, hhip, lerp(0, -8, emb), hh, [(hub_x - 30, fy), (hub_x + 28, fy)], sc=.86, face=-1 if emb > .5 else 1, flip=emb > .5, brow=-.5, mouth=-.9, eyes_closed=emb > .6, arm_sign=(-1, -1), t=t, head_tilt=4 * emb)
    # oro entre ambos
    pulse = .8 + .2 * math.sin(t * 5)
    glow(cv, gp[0], gp[1], 190 * pulse, '#ffd34a', 120); nug(cv, gp[0], gp[1], 1.0 + .06 * math.sin(t * 5), 1)
    if emb > .7:
        for i in range(7):
            k = ((t - 33.0) * .45 + i * .21) % 1; x = (wife_x + hub_x) / 2 + math.sin(i * 2.1 + t * 1.5) * 50; y = SURF - 380 - k * 260
            hearts(cv, x, y, 16 + 8 * (i % 3), int(255 * (1 - k)) * (1 if t > 33.0 else 0))
    # chispas doradas
    if t > 32.2:
        for i in range(26):
            r = random.Random(500 + i); k = ((t - 32.2) * r.uniform(.25, .6) + r.random()) % 1
            x = gp[0] + r.uniform(-260, 260) * k; y = gp[1] - 40 - r.uniform(40, 520) * k
            cv.drawCircle(x, y, r.uniform(2, 4.5) * (1 - k), P('#ffe58a', int(255 * (1 - k)), blend='add', blur=1))

def hearts(cv, x, y, s, a):
    p = skia.Path(); p.moveTo(x, y + s * .9); p.cubicTo(x - s * 1.6, y - s * .3, x - s * .5, y - s * 1.2, x, y - s * .4); p.cubicTo(x + s * .5, y - s * 1.2, x + s * 1.6, y - s * .3, x, y + s * .9)
    cv.drawPath(p, P('#ff4f8b', a, blur=6)); cv.drawPath(p, P('#ff6aa0', a))

# ───────────────────────── texto final (cinético) ─────────────────────────
QUOTE = [(["MEJORES", "SON", "DOS", "QUE", "UNO,"], '#ffffff'), (["PORQUE", "TIENEN", "MEJOR"], '#ffffff'), (["PAGA", "DE", "SU", "TRABAJO."], '#ffd24a')]
def draw_quote(cv, t):
    T0 = 36.0
    if t < T0 - .1: return
    size = 62; idx = 0; y = 190
    for li, (words, col) in enumerate(QUOTE):
        widths = [tw(w, size) for w in words]; sp = 20; total = sum(widths) + sp * (len(words) - 1); x = W / 2 - total / 2
        for w, ww in zip(words, widths):
            ta = T0 + idx * .22; k = clamp((t - ta) / .35); idx += 1
            if k > 0:
                sc = 1 + .55 * (1 - eout(k)); a = int(255 * clamp(k * 3))
                cv.save(); cv.translate(x + ww / 2, y - size * .35); cv.scale(sc, sc)
                if col != '#ffffff': text(cv, w, 0, size * .35, size, col, TF_B, a=int(a * .8), blur=14 + 6 * math.sin(t * 4))
                else: text(cv, w, 0, size * .35, size, '#9fb4ff', TF_B, a=int(a * .35), blur=12)
                text(cv, w, 0, size * .35, size, col, TF_B, a=a); cv.restore()
            x += ww + sp
        y += 88
    ka = clamp((t - (T0 + idx * .22 + .2)) / .6)
    if ka > 0:
        cv.drawLine(745 - 120 * ka, y + 6, 745 + 120 * ka, y + 6, P('#ffd24a', int(220 * ka), style='s', w=3, cap='r'))
        text(cv, "ECLESIASTÉS 4:9", 745, y + 62, 38, '#ffd24a', TF_M, a=int(255 * ka), spacing=6)

# ───────────────────────── cámara y composición ─────────────────────────
CAM = [(0, 540, 960, 1.0), (4, 520, 930, 1.05), (12, 560, 930, 1.08), (13.5, 420, 790, 1.18), (17, 380, 800, 1.2), (22.5, 420, 880, 1.1),
       (24.6, 700, 1250, 1.12), (25.9, 880, 1380, 1.35), (27.0, 880, 1380, 1.4), (28.4, 760, 1340, 1.18), (30, 520, 1220, 1.1), (31.6, 460, 820, 1.2),
       (33.0, 420, 700, 1.38), (34.2, 540, 900, 1.12), (36.0, 540, 960, 1.0), (42.6, 540, 960, 1.04)]
def camera(t):
    for (t0, x0, y0, z0), (t1, x1, y1, z1) in zip(CAM, CAM[1:]):
        if t0 <= t <= t1:
            k = eio((t - t0) / (t1 - t0)); return lerp(x0, x1, k), lerp(y0, y1, k), lerp(z0, z1, k)
    return CAM[-1][1:]

VIG = None
def render_frame(t, sf):
    global BG
    cv = sf.getCanvas(); cv.restoreToCount(1); cv.resetMatrix(); cv.clear(skia.ColorBLACK)
    fx, fy, z = camera(t); sx, sy, rot = shake_amp(t)
    fx = clamp(fx, W / 2 / z, W - W / 2 / z); fy = clamp(fy, H / 2 / z, H - H / 2 / z)
    cv.save(); cv.translate(W / 2 + sx, H / 2 + sy); cv.rotate(math.degrees(rot)); cv.scale(z * 1.012, z * 1.012); cv.translate(-fx, -fy)
    render_scene(cv, t)
    cv.restore()
    # viñeta + color
    cv.drawRect(skia.Rect.MakeWH(W, H), P('#000', shader=rad(W / 2, H * .5, H * .78, [('#000000', 0), ('#000000', 0), ('#02030a', 150)], [0, .55, 1])))
    draw_quote(cv, t)
    # fade in / out
    fa = 1 - sstep(0, .9, t); fb = sstep(DUR - 1.1, DUR, t)
    a = max(fa, fb)
    if a > 0: cv.drawRect(skia.Rect.MakeWH(W, H), P('#000', int(255 * a)))
    return sf

def frame_bytes(t, sf):
    render_frame(t, sf); img = sf.makeImageSnapshot()
    return img.toarray(colorType=skia.kBGRA_8888_ColorType).tobytes()

def main():
    global BG
    BG = build_bg()
    sf = skia.Surface(W, H)
    mode = sys.argv[1]
    if mode == 'frames':
        for a in sys.argv[2:]:
            t = float(a); render_frame(t, sf); sf.makeImageSnapshot().save(f"/tmp/claude-0/s/860037848131/scratchpad/prev_{t:05.1f}.png", skia.kPNG)
    elif mode == 'video':
        out, t1, t2 = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])      # frames [t1,t2)
        ff = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgra', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                               '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
        for f in range(t1, t2): ff.stdin.write(frame_bytes(f / FPS, sf))
        ff.stdin.close(); ff.wait()

if __name__ == '__main__': main()
