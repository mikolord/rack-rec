"""Draws the app icon: black aluminium square, a lens (two thin rings) and a red REC dot. Writes web/icon.svg and the PNGs."""
import os
from PIL import Image, ImageDraw

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')

SVG = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2a2d31"/><stop offset="1" stop-color="#0b0c0e"/></linearGradient>
<radialGradient id="r" cx=".4" cy=".35" r=".8"><stop offset="0" stop-color="#ff7a6e"/><stop offset="1" stop-color="#e5342a"/></radialGradient></defs>
<rect width="512" height="512" fill="url(#g)"/>
<rect x="1" y="1" width="510" height="510" fill="none" stroke="#fff" stroke-opacity=".08" stroke-width="2"/>
<circle cx="256" cy="256" r="150" fill="none" stroke="#eceef1" stroke-opacity=".85" stroke-width="10"/>
<circle cx="256" cy="256" r="104" fill="none" stroke="#eceef1" stroke-opacity=".35" stroke-width="5"/>
<circle cx="256" cy="256" r="50" fill="url(#r)"/>
</svg>
'''


def png(size):
    k = 4
    s = size * k
    im = Image.new('RGB', (s, s))
    d = ImageDraw.Draw(im)
    for y in range(s):                                  # vertical gradient
        t = y / s
        c = tuple(int(a + (b - a) * t) for a, b in zip((0x2a, 0x2d, 0x31), (0x0b, 0x0c, 0x0e)))
        d.line([(0, y), (s, y)], fill=c)
    cx = s / 2
    u = s / 512
    d.ellipse([cx - 150 * u, cx - 150 * u, cx + 150 * u, cx + 150 * u], outline=(0xd9, 0xdb, 0xde), width=max(1, int(10 * u)))
    d.ellipse([cx - 104 * u, cx - 104 * u, cx + 104 * u, cx + 104 * u], outline=(0x6b, 0x6e, 0x72), width=max(1, int(5 * u)))
    d.ellipse([cx - 50 * u, cx - 50 * u, cx + 50 * u, cx + 50 * u], fill=(0xee, 0x4a, 0x3e))
    return im.resize((size, size), Image.LANCZOS)


if __name__ == '__main__':
    open(os.path.join(WEB, 'icon.svg'), 'w', encoding='utf-8', newline='\n').write(SVG)
    for name, size in (('icon-192.png', 192), ('icon-512.png', 512), ('apple-touch-icon.png', 180)):
        png(size).save(os.path.join(WEB, name))
    print('icons ok')
