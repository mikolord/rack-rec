"""Generate application icons from the selected Viora artwork (Pillow on developer PC)."""
import base64
from pathlib import Path
from PIL import Image

web = Path(__file__).resolve().parent.parent / 'web'
im = Image.open(web / 'icon-source.jpg').convert('RGB')
for name, size in (('icon-192.png', 192), ('icon-512.png', 512), ('apple-touch-icon.png', 180)):
    im.resize((size, size), Image.Resampling.LANCZOS).save(web / name, optimize=True)
data = base64.b64encode((web / 'icon-512.png').read_bytes()).decode('ascii')
svg = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 512 512"><image width="512" height="512" xlink:href="data:image/png;base64,' + data + '"/></svg>\n'
(web / 'icon.svg').write_text(svg, encoding='utf8', newline='\n')
print('icons ok')
