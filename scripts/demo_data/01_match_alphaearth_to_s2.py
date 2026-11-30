"""Chips of AlphaEarth embeddings inside a local, nearly cloud-free S2 L1C scene of the same year."""
import json
import re
import subprocess
from pathlib import Path

import pandas as pd
import rasterio as rio

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)
chips = pd.read_parquet('/data/AE-samples/chips_1024/index.parquet')
tiles = pd.read_parquet('/data/AE-samples/aef_index.parquet', columns=['path', 'year', 'utm_west', 'utm_north'])
chips = chips.merge(tiles, on=['path', 'year'], how='left')
chips = chips[chips.nodata_frac == 0]
chips['x0'] = chips.utm_west + chips.block_col * 10240
chips['y1'] = chips.utm_north - chips.block_row * 10240
print(len(chips), 'complete chips')

ROOT = '/mnt/raid/data/s2get/Sentinel-2/MSI/L1C'
safes = subprocess.run(['find', ROOT, '-mindepth', '4', '-maxdepth', '4', '-name', '*.SAFE'],
                       capture_output=True, text=True).stdout.split()
rows = []
for p in safes:
    m = re.search(r'MSIL1C_(\d{4})\d{4}T\d{6}_N\d{4}_R\d{3}_T(\d\d)(\w)(\w\w)_', p)
    if not m or int(m[1]) < 2017:
        continue
    zone, band = int(m[2]), m[3]
    epsg = (32600 if band >= 'N' else 32700) + zone
    sub = chips[(chips.year == int(m[1])) & (chips.crs == f'EPSG:{epsg}')]
    if sub.empty:
        continue
    jp2 = list(Path(p).glob('GRANULE/*/IMG_DATA/*_B02.jp2'))
    if not jp2:
        continue
    with rio.open(jp2[0]) as f:
        b = f.bounds
    inside = sub[(sub.x0 >= b.left) & (sub.x0 + 10240 <= b.right) & (sub.y1 <= b.top) & (sub.y1 - 10240 >= b.bottom)]
    if inside.empty:
        continue
    mtd = Path(p) / 'MTD_MSIL1C.xml'
    if not mtd.exists():
        continue
    text = mtd.read_text(errors='ignore')
    cloud = float(re.search(r'Cloud_Coverage_Assessment>([\d.]+)<', text)[1])
    if cloud > 10 or len(list(Path(p).glob('GRANULE/*/IMG_DATA/*_B??.jp2'))) != 13:
        continue
    offset = int((re.search(r'RADIO_ADD_OFFSET[^>]*>(-?\d+)<', text) or [0, 0])[1])
    for _, c in inside.iterrows():
        rows.append(dict(safe=p, cloud=cloud, offset=offset, chip_id=int(c.chip_id), shard=int(c.shard),
                         slot=int(c.slot), year=int(c.year), crs=c.crs, x0=float(c.x0), y1=float(c.y1),
                         lon=float(c.lon), lat=float(c.lat)))
json.dump(rows, open(f'{T}/ae_matches.json', 'w'))
df = pd.DataFrame(rows)
print(len(df), 'chip/scene pairs,', df.chip_id.nunique(), 'chips')
print(df.groupby('chip_id').cloud.min().describe())
