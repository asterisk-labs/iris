"""List usable L1C scenes: full data present, 20 to 70 % cloud, few nodata pixels."""
import json
import random
import re
import subprocess
from pathlib import Path

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)

ROOT = '/mnt/raid/data/s2get/Sentinel-2/MSI/L1C'
out = subprocess.run(['find', ROOT, '-mindepth', '4', '-maxdepth', '4', '-name', '*.SAFE'],
                     capture_output=True, text=True).stdout.split()
print(len(out), 'scenes')
by_tile = {}
for p in out:
    m = re.search(r'_(\d{8})T\d{6}_N(\d{4})_R\d{3}_T(\w{5})_', p)
    if m:
        by_tile.setdefault(m.group(3), []).append(p)
print(len(by_tile), 'tiles')
random.seed(1)
found = []
for tile, scenes in sorted(by_tile.items()):
    random.shuffle(scenes)
    for p in scenes[:12]:
        xml = Path(p) / 'MTD_MSIL1C.xml'
        if not xml.exists():
            continue
        text = xml.read_text(errors='ignore')
        m = re.search(r'Cloud_Coverage_Assessment>([\d.]+)<', text)
        if not m or not 20 <= float(m.group(1)) <= 70:
            continue
        bands = list(Path(p).glob('GRANULE/*/IMG_DATA/*_B??.jp2'))
        if len(bands) != 13 or min(b.stat().st_size for b in bands) < 1e5:
            continue
        size = sum(b.stat().st_size for b in bands) / 1e6
        found.append({'path': p, 'tile': tile, 'cloud': float(m.group(1)), 'mb': round(size),
                      'offset': int((re.search(r'RADIO_ADD_OFFSET[^>]*>(-?\d+)<', text) or [0, 0])[1])})
        break
json.dump(found, open(f'{T}/scenes.json', 'w'))
print(len(found), 'usable, one per tile')
for f in found:
    print(f['tile'], re.search(r'_(\d{8})T', f['path']).group(1), f['cloud'], f['mb'], f['offset'])
