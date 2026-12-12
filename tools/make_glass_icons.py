"""Wrap the flat "기타" icons (icons/mascots/*.svg) in the CANA glass-3D tile used by the brand icons.

Each flat icon is a rounded square <rect ... fill="#hex"/> plus a glyph. The output keeps the glyph untouched
and replaces the flat square with: extruded wall, gradient body, white rim, light streak, glyph shadow.
Already-converted files carry GLASS_MARK and are skipped, so the script is safe to re-run.

    python tools/make_glass_icons.py
"""
import colorsys
import re
import sys
from pathlib import Path

ICON_DIR = Path(__file__).resolve().parent.parent / "twogphone_assets" / "static" / "icons" / "mascots"
GLASS_MARK = "<!-- cana-glass -->"
RECT_RE = re.compile(r'<rect\b[^>]*\bfill="(#[0-9a-fA-F]{6})"[^>]*/>')
SVG_RE = re.compile(r'<svg\b([^>]*)>(.*)</svg>\s*$', re.S)


def shade(hex_color: str, light: float, sat: float = 1.0) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb(h, max(0.0, min(1.0, light)), max(0.0, min(1.0, s * sat)))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def glassify(src: str) -> str:
    m = SVG_RE.search(src)
    if not m:
        raise ValueError("no <svg> root")
    attrs, inner = m.group(1), m.group(2)
    vb = re.search(r'viewBox="([^"]+)"', attrs).group(1)
    rect = RECT_RE.search(inner)
    if not rect:
        raise ValueError("no flat background rect")
    base = rect.group(1)
    glyph = inner.replace(rect.group(0), "", 1).strip()
    hi, mid, lo, deep = shade(base, 0.86, 0.9), shade(base, 0.6, 1.1), shade(base, 0.42, 1.1), shade(base, 0.26, 1.0)
    tile = '<rect x="5" y="4" width="54" height="54" rx="16"/>'
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{GLASS_MARK}
<defs>
<linearGradient id="body" x1="0" y1="0" x2=".35" y2="1"><stop offset="0" stop-color="{hi}" stop-opacity=".96"/><stop offset=".3" stop-color="{mid}" stop-opacity=".95"/><stop offset=".62" stop-color="{lo}" stop-opacity=".98"/><stop offset=".88" stop-color="{mid}" stop-opacity=".97"/><stop offset="1" stop-color="{hi}" stop-opacity=".92"/></linearGradient>
<linearGradient id="wall" x1="0" y1="0" x2=".35" y2="1"><stop offset="0" stop-color="{mid}"/><stop offset=".45" stop-color="{lo}"/><stop offset=".8" stop-color="{deep}"/><stop offset="1" stop-color="{mid}"/></linearGradient>
<linearGradient id="rim" x1=".18" y1=".05" x2=".85" y2=".9"><stop offset="0" stop-color="#fff"/><stop offset=".35" stop-color="#fff" stop-opacity=".85"/><stop offset=".55" stop-color="#fff" stop-opacity=".12"/><stop offset=".83" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity=".92"/></linearGradient>
<linearGradient id="light" x1="0" y1=".3" x2="1" y2=".65"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset=".18" stop-color="#fff" stop-opacity=".16"/><stop offset=".55" stop-color="#fff" stop-opacity=".02"/><stop offset=".78" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity=".02"/></linearGradient>
<clipPath id="inside">{tile}</clipPath>
<filter id="lift" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="1.4" stdDeviation="1.1" flood-color="{deep}" flood-opacity=".55"/></filter>
</defs>
<g fill="url(#wall)"><rect x="5" y="7.2" width="54" height="54" rx="16"/><rect x="5" y="5.9" width="54" height="54" rx="16"/></g>
<g fill="url(#body)">{tile}</g>
<g clip-path="url(#inside)">
<path d="M0 0H64V15Q46 17.5 32 22.5T0 31Z" fill="url(#light)"/>
<svg x="5" y="4" width="54" height="54" viewBox="{vb}" overflow="visible" filter="url(#lift)">{glyph}</svg>
<path d="M14 9.2H40M10 30v-7" fill="none" stroke="#fff" stroke-width="1.1" stroke-linecap="round" opacity=".8"/>
</g>
<rect x="5" y="4" width="54" height="54" rx="16" fill="none" stroke="url(#rim)" stroke-width="1.3"/>
</svg>
"""


def main() -> int:
    done = 0
    for fp in sorted(ICON_DIR.glob("*.svg")):
        src = fp.read_text(encoding="utf-8")
        if GLASS_MARK in src:
            continue
        fp.write_text(glassify(src), encoding="utf-8")
        done += 1
        print("glass", fp.name)
    print(f"{done} converted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
