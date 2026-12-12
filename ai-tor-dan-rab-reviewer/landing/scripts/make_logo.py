"""Membuat logo Jeli (SVG): lambang, lambang + nama (terang/gelap), dan favicon.
Bentuk mengikuti karakter 3D: badan tinggi bersudut membulat (superelips) dengan tepi berbulu, tanduk kecil, tangan dayung.
Teks "Jeli" diubah menjadi path dari font Bricolage Grotesque 800 (lisensi OFL) supaya tidak bergantung pada font terpasang.
Jalankan: python scripts/make_logo.py   (butuh: pip install fonttools; npm ci untuk berkas font)
"""
import math, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUB = ROOT / "public"
PUB.mkdir(exist_ok=True)

BLUE_L, BLUE_D, YEL_L, YEL_D, INK, NAVY = "#eef9fe", "#a4d4ee", "#ffe566", "#f0b90a", "#0a1020", "#00336c"


def fluffy(cx, cy, rx, ry, n=2.9, bumps=40, amp=0.022, steps=300):
    """Superelips berpinggir bergelombang halus (kesan bulu)."""
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        x = math.copysign(abs(c) ** (2 / n), c)
        y = math.copysign(abs(s) ** (2 / n), s)
        wob = 1 + amp * math.sin(bumps * t) + amp * 0.5 * math.sin(bumps * 1.7 * t + 1.3)
        w = 1 + 0.05 * y
        pts.append((cx + rx * x * w * wob, cy + ry * y * wob))
    return "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"


def mark_group():
    body = fluffy(32, 38.6, 17.4, 24.6)
    return f"""
  <defs>
    <radialGradient id="jb" cx="38%" cy="26%" r="85%">
      <stop offset="0" stop-color="{BLUE_L}"/><stop offset="1" stop-color="{BLUE_D}"/>
    </radialGradient>
    <linearGradient id="jy" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{YEL_L}"/><stop offset="1" stop-color="{YEL_D}"/>
    </linearGradient>
  </defs>
  <path d="M16.2 19.6 C13.4 15 13.8 10.6 15.6 8.4 C19.8 10.6 22.6 14.4 23.6 19.6 Z" fill="url(#jy)"/>
  <path d="M47.8 19.6 C50.6 15 50.2 10.6 48.4 8.4 C44.2 10.6 41.4 14.4 40.4 19.6 Z" fill="url(#jy)"/>
  <ellipse cx="14.3" cy="42" rx="3.4" ry="8.6" transform="rotate(7 14.3 42)" fill="url(#jy)"/>
  <ellipse cx="49.7" cy="42" rx="3.4" ry="8.6" transform="rotate(-7 49.7 42)" fill="url(#jy)"/>
  <ellipse cx="24.4" cy="62.2" rx="4.6" ry="2.3" fill="url(#jy)"/>
  <ellipse cx="39.6" cy="62.2" rx="4.6" ry="2.3" fill="url(#jy)"/>
  <path d="{body}" fill="url(#jb)" stroke="#5aa6d4" stroke-width="0.9" stroke-linejoin="round"/>
  <ellipse cx="26.6" cy="25.4" rx="1.9" ry="2.2" fill="{INK}"/>
  <ellipse cx="37.4" cy="25.4" rx="1.9" ry="2.2" fill="{INK}"/>
  <circle cx="26" cy="24.4" r="0.62" fill="#fff"/>
  <circle cx="36.8" cy="24.4" r="0.62" fill="#fff"/>
  <path d="M29.6 29.4 H34.4" stroke="{INK}" stroke-width="1.35" stroke-linecap="round" fill="none"/>
"""


def word_path(size=40):
    """Path teks 'Jeli' dari font; kembalikan (d, lebar) pada ukuran font tertentu."""
    from fontTools.ttLib import TTFont
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    f = TTFont(str(ROOT / "node_modules/@fontsource/bricolage-grotesque/files/bricolage-grotesque-latin-800-normal.woff"))
    gs, cmap, hmtx = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
    scale = size / f["head"].unitsPerEm
    x = 0.0
    pen = SVGPathPen(gs)
    for ch in "Jeli":
        g = cmap[ord(ch)]
        gs[g].draw(TransformPen(pen, (scale, 0, 0, -scale, x, 0)))
        x += hmtx[g][0] * scale - 1.2  # rapatkan sedikit, seperti tracking -0.04em
    return pen.getCommands(), x


def svg(w, h, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Jeli">{body}</svg>\n'


def main():
    mark = mark_group()
    (PUB / "logo-mark.svg").write_text(svg(64, 64, mark), encoding="utf-8")
    (PUB / "favicon.svg").write_text(svg(64, 64, mark), encoding="utf-8")
    try:
        d, wpx = word_path(44)
    except Exception as e:  # fontTools atau font tidak ada: lewati logo bertulisan
        print("Lewati wordmark:", e, file=sys.stderr)
        return
    for name, col in (("logo-wordmark.svg", NAVY), ("logo-wordmark-light.svg", "#ffffff")):
        W = 64 + 12 + math.ceil(wpx)
        body = f'<g>{mark}</g><path transform="translate(76,49)" d="{d}" fill="{col}"/>'
        (PUB / name).write_text(svg(W, 64, body), encoding="utf-8")
    print("OK ->", PUB)


main()
