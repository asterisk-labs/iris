"""Best 1024 px window of each shortlisted scene, as a contact sheet."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio as rio
from PIL import Image, ImageDraw
from rasterio.enums import Resampling

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)
scenes = [s for s in json.load(open(f'{T}/scenes.json')) if s['mb'] > 450]
groups = {}
for s in scenes:
    groups.setdefault(s['tile'][:3], []).append(s)
# one scene per UTM zone and latitude band, then spread over the list
pool = [sorted(g, key=lambda s: abs(s['cloud'] - 40))[0] for g in groups.values()]
pool.sort(key=lambda s: s['tile'])
pick = [pool[int(i)] for i in np.linspace(0, len(pool) - 1, min(30, len(pool)))]


def band(scene, name, size):
    f = next(Path(scene['path']).glob(f'GRANULE/*/IMG_DATA/*_{name}.jp2'))
    with rio.open(f) as src:
        return src.read(1, out_shape=(size, size), resampling=Resampling.average).astype('float32')


def work(scene):
    try:
        # 5490 px is 20 m; work at 120 m
        n = 915
        raw = {b: band(scene, b, n) for b in ('B02', 'B03', 'B04', 'B08', 'B10', 'B11')}
        valid = raw['B02'] > 0
        r = {b: np.clip((v + scene['offset']) / 1e4, 0, 1.5) for b, v in raw.items()}
        ndsi = (r['B03'] - r['B11']) / (r['B03'] + r['B11'] + 1e-6)
        cloud = (r['B02'] > 0.22) & (r['B11'] > 0.12) & (ndsi < 0.6) & valid
        dark = (r['B08'] < 0.12) & (r['B11'] < 0.10) & ~cloud & valid
        w = 85  # 10.2 km
        best = None
        for y in range(0, n - w, 20):
            for x in range(0, n - w, 20):
                s = np.s_[y:y + w, x:x + w]
                if valid[s].mean() < 1:
                    continue
                c, d = cloud[s].mean(), dark[s].mean()
                score = -abs(c - 0.35) - 0.8 * abs(d - 0.12)
                if best is None or score > best[0]:
                    best = (score, y * 12, x * 12, c, d)
        if best is None:
            return None
        _, y, x, c, d = best
        rgb = []
        for b in ('B04', 'B03', 'B02'):
            f = next(Path(scene['path']).glob(f'GRANULE/*/IMG_DATA/*_{b}.jp2'))
            with rio.open(f) as src:
                rgb.append(src.read(1, window=rio.windows.Window(x, y, 1024, 1024), out_shape=(256, 256)))
        rgb = np.clip((np.dstack(rgb).astype('float32') + scene['offset']) / 1e4 / 0.4, 0, 1)
        return dict(scene, y=y, x=x, c=float(c), d=float(d)), (rgb * 255).astype('uint8')
    except Exception as error:
        print(scene['tile'], error)
        return None


with ThreadPoolExecutor(8) as ex:
    res = [r for r in ex.map(work, pick) if r]
sheet = Image.new('RGB', (6 * 260, ((len(res) + 5) // 6) * 276))
draw = ImageDraw.Draw(sheet)
for i, (s, rgb) in enumerate(res):
    px, py = (i % 6) * 260, (i // 6) * 276
    sheet.paste(Image.fromarray(rgb), (px, py + 16))
    draw.text((px + 2, py + 2), f"{i} {s['tile']} {re.search(r'_(\d{8})T', s['path'])[1]} c{s['c']:.2f} d{s['d']:.2f}", fill='white')
sheet.save(f'{T}/sheet.png')
json.dump([r[0] for r in res], open(f'{T}/short.json', 'w'))
print(len(res))
