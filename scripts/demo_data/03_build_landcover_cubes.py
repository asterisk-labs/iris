"""Ten 1024 x 1024 datacubes: 13 Sentinel-2 L1C bands and 64 AlphaEarth bands of the same year."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio as rio
from PIL import Image
from rasterio.enums import Resampling

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)
OUT = Path('/home/ali/projects/iris/ae-landcover')
PICK = [0, 2, 4, 5, 8, 10, 15, 20, 21, 23]
good = json.load(open(f'{T}/ae_good.json'))
S2 = ['B01', 'B02', 'B03', 'B04', 'B05', 'B06', 'B07', 'B08', 'B8A', 'B09', 'B10', 'B11', 'B12']


def build(r):
    date = Path(r['safe']).name[11:19]
    image_id = f"{r['lat']:.2f}N_{r['lon']:.2f}E_{date}".replace('-', 'm')
    d = OUT / 'images' / image_id
    d.mkdir(parents=True)
    bands = []
    for b in S2:
        f = next(Path(r['safe']).glob(f'GRANULE/*/IMG_DATA/*_{b}.jp2'))
        with rio.open(f) as src:
            win = rio.windows.from_bounds(r['x0'], r['y1'] - 10240, r['x0'] + 10240, r['y1'], src.transform)
            v = src.read(1, window=win, out_shape=(1024, 1024), resampling=Resampling.bilinear).astype('int32')
        bands.append(np.clip(v + r['offset'], 0, 32767))
    shard = np.load(f"/data/AE-samples/chips_1024/shard_{r['shard']:04d}.npy", mmap_mode='r')
    ae = np.asarray(shard[r['slot']]).astype('int16')
    cube = np.concatenate([np.stack(bands).astype('int16'), ae])
    transform = rio.transform.from_origin(r['x0'], r['y1'], 10, 10)
    profile = dict(driver='GTiff', dtype='int16', count=77, width=1024, height=1024, crs=r['crs'],
                   transform=transform, tiled=True, blockxsize=256, blockysize=256, interleave='band',
                   compress='deflate', predictor=2)
    with rio.open(d / 'cube.tif', 'w', **profile) as dst:
        dst.write(cube)
        for i, name in enumerate(S2 + [f'A{k:02d}' for k in range(64)], 1):
            dst.set_band_description(i, name)
    rgb = (np.clip(cube[[3, 2, 1]] / 2500, 0, 1) * 255).astype('uint8').transpose(1, 2, 0)
    Image.fromarray(rgb).resize((256, 256)).save(d / 'thumbnail.png')
    (d / 'metadata.json').write_text(json.dumps({
        'sentinel-2': Path(r['safe']).name, 'alphaearth year': r['year'], 'alphaearth chip': r['chip_id'],
        'latitude': round(r['lat'], 4), 'longitude': round(r['lon'], 4), 'crs': r['crs'],
        'bands': 'B1-B13 Sentinel-2 L1C reflectance x 10000; B14-B77 AlphaEarth embedding, raw int8',
    }, indent=1))
    return image_id, ae.reshape(64, -1)[:, ::97]


OUT.mkdir()
with ThreadPoolExecutor(5) as ex:
    res = list(ex.map(build, [good[i] for i in PICK]))
samples = np.concatenate([s for _, s in res], axis=1).astype('float32')
std = samples.std(1)
dims = [int(i) for i in np.argsort(std)[::-1][:3]]
lo, hi = [float(np.percentile(samples[dims], q)) for q in (2, 98)]
print([i for i, _ in res])
print('embedding dims with most variance:', dims, 'range', lo, hi)
json.dump({'dims': dims, 'lo': lo, 'hi': hi}, open(f'{T}/ae_dims.json', 'w'))
