"""A time-series test project: per location, one AlphaEarth chip and up to 18 Sentinel-2 dates of its year.

Writes /home/ali/projects/iris/ts-landcover/images/
    s2/<location>@<YYYY-MM-DD>.tif   13 Sentinel-2 L1C bands, reflectance x 10000, int16
    ae/<location>.tif                64 AlphaEarth bands, raw int8 stored as int16
    thumbs/<location>@<date>.png     256 px true colour

The chips are three of the ae-landcover ones in the dense tiles 37UCB, 37UDB
and 37VCC. Scenes are screened at 160 m: no more than 0.5% of the chip
without data, and under 40% of it bright in blue (cloud or snow). Of those,
the clearest per 20-day bin is kept, at most 18 a location.

Run pinned: GDAL_NUM_THREADS=1 taskset -c 48-63 .venv/bin/python ts_01_build.py
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio as rio
from PIL import Image
from rasterio.enums import Resampling

OUT = Path('/home/ali/projects/iris/ts-landcover/images')
L1C = Path('/mnt/raid/data/s2get/Sentinel-2/MSI/L1C')
S2 = ['B01', 'B02', 'B03', 'B04', 'B05', 'B06', 'B07', 'B08', 'B8A', 'B09', 'B10', 'B11', 'B12']
# name, AlphaEarth chip id, Sentinel-2 tile
LOCATIONS = [
    ('55.38N_38.65E', 8575, '37UDB'),
    ('55.01N_36.61E', 35899, '37UCB'),
    ('56.31N_37.42E', 10036, '37VCC'),
]
MAX_DATES = 18


def chip_info(chip_id):
    chips = pd.read_parquet('/data/AE-samples/chips_1024/index.parquet')
    tiles = pd.read_parquet('/data/AE-samples/aef_index.parquet', columns=['path', 'year', 'utm_west', 'utm_north'])
    c = chips[chips.chip_id == chip_id].merge(tiles, on=['path', 'year']).iloc[0]
    return dict(shard=int(c.shard), slot=int(c.slot), year=int(c.year), crs=c.crs,
                x0=float(c.utm_west + c.block_col * 10240), y1=float(c.utm_north - c.block_row * 10240))


def scenes(tile, year):
    """One SAFE per sensing date, the latest processing baseline."""
    best = {}
    for p in sorted(L1C.glob(f'{year}/*/*/*_T{tile}_*.SAFE')):
        m = re.search(r'MSIL1C_(\d{8})T\d{6}_N(\d{4})_', p.name)
        if m and (m[1] not in best or m[2] > best[m[1]][0]):
            best[m[1]] = (m[2], p)
    return {d: p for d, (_, p) in sorted(best.items())}


def read_band(safe, band, chip, size, offset):
    f = next(safe.glob(f'GRANULE/*/IMG_DATA/*_{band}.jp2'))
    with rio.open(f) as src:
        win = rio.windows.from_bounds(chip['x0'], chip['y1'] - 10240, chip['x0'] + 10240, chip['y1'], src.transform)
        v = src.read(1, window=win, out_shape=(size, size), resampling=Resampling.bilinear,
                     boundless=True, fill_value=0).astype('int32')
    return v, np.clip(v + offset, 0, 32767)


def offset_of(safe):
    text = (safe / 'MTD_MSIL1C.xml').read_text(errors='ignore')
    return int((re.search(r'RADIO_ADD_OFFSET[^>]*>(-?\d+)<', text) or [0, 0])[1])


def screen(args):
    d, safe, chip = args
    try:
        offset = offset_of(safe)
        raw, blue = read_band(safe, 'B02', chip, 64, offset)
    except Exception as error:  # missing bands, broken jp2
        return d, None, str(error)
    return d, dict(nodata=float((raw == 0).mean()), bright=float((blue > 1800).mean())), None


def write_date(args):
    loc, d, safe, chip = args
    offset = offset_of(safe)
    cube = np.stack([read_band(safe, b, chip, 1024, offset)[1] for b in S2]).astype('int16')
    image_id = f'{loc}@{d[:4]}-{d[4:6]}-{d[6:]}'
    profile = dict(driver='GTiff', dtype='int16', count=13, width=1024, height=1024, crs=chip['crs'],
                   transform=rio.transform.from_origin(chip['x0'], chip['y1'], 10, 10), tiled=True,
                   blockxsize=256, blockysize=256, interleave='band', compress='deflate', predictor=2)
    with rio.open(OUT / 's2' / f'{image_id}.tif', 'w', **profile) as dst:
        dst.write(cube)
        for i, name in enumerate(S2, 1):
            dst.set_band_description(i, name)
    rgb = (np.clip(cube[[3, 2, 1]] / 2500, 0, 1) * 255).astype('uint8').transpose(1, 2, 0)
    Image.fromarray(rgb).resize((256, 256)).save(OUT / 'thumbs' / f'{image_id}.png')
    return image_id


def pick(screened):
    """The clearest scene per 20-day bin, at most MAX_DATES."""
    ok = {d: s for d, s in screened.items() if s and s['nodata'] < 0.005 and s['bright'] < 0.4}
    bins = {}
    for d, s in ok.items():
        b = date(int(d[:4]), int(d[4:6]), int(d[6:])).timetuple().tm_yday // 20
        if b not in bins or s['bright'] < ok[bins[b]]['bright']:
            bins[b] = d
    chosen = sorted(bins.values(), key=lambda d: ok[d]['bright'])[:MAX_DATES]
    return sorted(chosen)


def main():
    for sub in ('s2', 'ae', 'thumbs'):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    summary = {}
    with ThreadPoolExecutor(12) as pool:
        for loc, chip_id, tile in LOCATIONS:
            chip = chip_info(chip_id)
            found = scenes(tile, chip['year'])
            screened = {}
            for d, s, err in pool.map(screen, [(d, p, chip) for d, p in found.items()]):
                screened[d] = s
                if err:
                    print(f'  {loc} {d}: skipped, {err[:80]}')
            dates = pick(screened)
            print(f'{loc} ({tile}, {chip["year"]}): {len(found)} dates, {len(dates)} kept:', ' '.join(dates))
            ids = list(pool.map(write_date, [(loc, d, found[d], chip) for d in dates]))

            shard = np.load(f"/data/AE-samples/chips_1024/shard_{chip['shard']:04d}.npy", mmap_mode='r')
            ae = np.asarray(shard[chip['slot']]).astype('int16')
            profile = dict(driver='GTiff', dtype='int16', count=64, width=1024, height=1024, crs=chip['crs'],
                           transform=rio.transform.from_origin(chip['x0'], chip['y1'], 10, 10), tiled=True,
                           blockxsize=256, blockysize=256, interleave='band', compress='deflate', predictor=2)
            with rio.open(OUT / 'ae' / f'{loc}.tif', 'w', **profile) as dst:
                dst.write(ae)
            summary[loc] = dict(tile=tile, year=chip['year'], chip=chip_id, crs=chip['crs'],
                                scenes={i: found[d].name for i, d in zip(ids, dates, strict=True)},
                                screening={d: screened[d] for d in dates})
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
