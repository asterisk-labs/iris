import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio as rio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import transform as warp

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)

OUT = Path('/home/ali/projects/iris/s2-cloud-test')
short = json.load(open(f'{T}/short.json'))
BANDS = ['B01', 'B02', 'B03', 'B04', 'B05', 'B06', 'B07', 'B08', 'B8A', 'B09', 'B10', 'B11', 'B12']
SIZE = 1024
# One image is not square, to exercise per-image shapes
HEIGHT = {'33XVH': 768}


def build(s):
    date = re.search(r'_(\d{8})T', s['path'])[1]
    image_id = f"{s['tile']}_{date}"
    d = OUT / 'images' / image_id
    d.mkdir(parents=True)
    h = HEIGHT.get(s['tile'], SIZE)
    cube = []
    for b in BANDS:
        f = next(Path(s['path']).glob(f'GRANULE/*/IMG_DATA/*_{b}.jp2'))
        with rio.open(f) as src:
            k = round(src.res[0] / 10)
            win = rio.windows.Window(s['x'] / k, s['y'] / k, SIZE / k, h / k)
            cube.append(src.read(1, window=win, out_shape=(h, SIZE), resampling=Resampling.bilinear))
            if k == 1:
                crs, tr = src.crs, src.window_transform(win)
    refl = np.clip((np.stack(cube).astype('float32') + s['offset']) / 1e4, 0, None)
    profile = dict(driver='GTiff', dtype='float32', count=13, width=SIZE, height=h, crs=crs, transform=tr,
                   tiled=True, blockxsize=256, blockysize=256, interleave='band', compress='deflate', predictor=3)
    with rio.open(d / 's2.tif', 'w', **profile) as dst:
        dst.write(refl)
        for i, b in enumerate(BANDS, 1):
            dst.set_band_description(i, b)
    rgb = (np.clip(refl[[3, 2, 1]] / 0.4, 0, 1) * 255).astype('uint8').transpose(1, 2, 0)
    Image.fromarray(rgb).resize((256, 256 * h // SIZE)).save(d / 'thumbnail.png')
    lon, lat = warp(crs, 'EPSG:4326', [tr.c + SIZE * 5], [tr.f - h * 5])
    (d / 'metadata.json').write_text(json.dumps({
        'product': Path(s['path']).name, 'tile': s['tile'], 'date': f'{date[:4]}-{date[4:6]}-{date[6:]}',
        'scene cloud cover (%)': round(s['cloud'], 1), 'latitude': round(lat[0], 4), 'longitude': round(lon[0], 4),
    }, indent=1))
    return image_id, refl.shape, round(float(refl.max()), 2), round(lat[0], 2), round(lon[0], 2)


OUT.mkdir()
with ThreadPoolExecutor(5) as ex:
    for r in ex.map(build, [short[i] for i in (4, 8, 10, 11, 16, 18, 19, 20, 21, 24)]):
        print(r)


def rgb(*bands):
    return [f'$S2.B{BANDS.index(b) + 1}' for b in bands]


one = {b: f'$S2.B{BANDS.index(b) + 1}' for b in BANDS}
config = {
    'name': 's2-cloud-test', 'host': '127.0.0.1', 'port': 5050,
    'images': {'path': {'S2': 'images/{id}/s2.tif'}, 'thumbnails': 'images/{id}/thumbnail.png',
               'metadata': 'images/{id}/metadata.json'},
    'classes': [
        {'name': 'Clear', 'description': 'No cloud and no cloud shadow. Snow, ice and water count as clear.',
         'colour': [255, 255, 255, 0], 'user_colour': [0, 255, 255, 70]},
        {'name': 'Cloud', 'description': 'Thick or thin cloud.', 'colour': [255, 255, 0, 70]},
        {'name': 'Shadow', 'description': 'Shadow cast by a cloud. Not terrain shadow.', 'colour': [255, 0, 0, 70]},
    ],
    'views': {
        'RGB': {'type': 'image', 'description': 'True colour', 'data': rgb('B04', 'B03', 'B02'), 'vmin': 0, 'vmax': 0.4},
        'Dark': {'type': 'image', 'description': 'True colour, stretched for shadows', 'data': rgb('B04', 'B03', 'B02'), 'vmin': 0, 'vmax': 0.15},
        'NIR': {'type': 'image', 'description': 'Near infrared, red, green. Vegetation is red.', 'data': rgb('B08', 'B04', 'B03'), 'vmin': 0, 'vmax': 0.5},
        'SWIR': {'type': 'image', 'description': 'Snow and ice are cyan, cloud is white.', 'data': rgb('B12', 'B11', 'B04'), 'vmin': 0, 'vmax': 0.5},
        'Cirrus': {'type': 'image', 'description': 'Band 10: high cloud only', 'data': one['B10'], 'cmap': 'gray', 'vmin': 0, 'vmax': 0.02},
        'NDSI': {'type': 'image', 'description': 'High over snow, low over cloud',
                 'data': f"({one['B03']}-{one['B11']})/({one['B03']}+{one['B11']}+0.0001)", 'cmap': 'viridis', 'vmin': -0.5, 'vmax': 1},
        'Edges': {'type': 'image', 'description': 'Edges in the green band', 'data': f"edges({one['B03']})", 'cmap': 'gray', 'clip': 1},
    },
    'view_groups': {'default': ['RGB', 'Dark', 'Cirrus'], 'snow': ['RGB', 'SWIR', 'NDSI'], 'shadow': ['Dark', 'NIR'], 'single': ['RGB']},
    'segmentation': {'path': 'masks/{id}.png', 'mask_encoding': 'rgb', 'score': 'f1', 'prioritise_unmarked_images': True},
}
(OUT / 's2-cloud-test.json').write_text(json.dumps(config, indent=2))
