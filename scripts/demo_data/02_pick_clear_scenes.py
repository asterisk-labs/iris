"""For each chip with local embeddings, the clearest S2 scene that covers all of it."""
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio as rio
from PIL import Image, ImageDraw

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)
rows = [r for r in json.load(open(f'{T}/ae_matches.json'))
        if Path(f"/data/AE-samples/chips_1024/shard_{r['shard']:04d}.npy").exists()]
by_chip = defaultdict(list)
for r in rows:
    by_chip[r['chip_id']].append(r)
print(len(by_chip), 'chips with local embeddings')


def window(r, band, px):
    f = next(Path(r['safe']).glob(f'GRANULE/*/IMG_DATA/*_{band}.jp2'))
    with rio.open(f) as src:
        win = rio.windows.from_bounds(r['x0'], r['y1'] - 10240, r['x0'] + 10240, r['y1'], src.transform)
        return src.read(1, window=win, out_shape=(px, px), boundless=True, fill_value=0)


def choose(scenes):
    def month(r):
        return int(Path(r['safe']).name[15:17])
    scenes = sorted(scenes, key=lambda r: (r['cloud'], abs(month(r) - (7 if r['lat'] > 0 else 1))))
    for r in scenes:
        b2 = window(r, 'B02', 64).astype('float32')
        valid = (b2 > 0).mean()
        bright = ((b2 + r['offset']) / 1e4 > 0.2).mean()
        if valid == 1 and bright < 0.03:
            return dict(r, bright=float(bright))
    return None


with ThreadPoolExecutor(8) as ex:
    good = [r for r in ex.map(choose, by_chip.values()) if r]
print(len(good), 'chips with a full, clear scene')
PX = 160
sheet = Image.new('RGB', (6 * (PX + 4), ((len(good) + 5) // 6) * (PX + 14)))
draw = ImageDraw.Draw(sheet)
for i, r in enumerate(good):
    rgb = np.dstack([window(r, b, PX) for b in ('B04', 'B03', 'B02')]).astype('float32')
    rgb = (np.clip((rgb + r['offset']) / 1e4 / 0.25, 0, 1) * 255).astype('uint8')
    x, y = (i % 6) * (PX + 4), (i // 6) * (PX + 14)
    sheet.paste(Image.fromarray(rgb), (x, y + 12))
    draw.text((x + 1, y), f"{i} {Path(r['safe']).name[11:19]} {r['lat']:.1f},{r['lon']:.1f}", fill='white')
sheet.save(f'{T}/ae_good.png')
json.dump(good, open(f'{T}/ae_good.json', 'w'))
