"""The project file of the time-series test project built by ts_01_build.py."""
import json
from pathlib import Path

OUT = Path('/home/ali/projects/iris/ts-landcover')


def colour(r, g, b, a=130):
    return [r, g, b, a]


config = {
    'name': 'ts-landcover',
    'port': 5070,
    'images': {
        'path': {'S2': 'images/s2/{id}.tif', 'AE': 'images/ae/{location}.tif'},
        'thumbnails': 'images/thumbs/{id}.png',
        'timeseries': True,
        # 15 dates of 13 bands and the 64-band embedding stay in memory
        'cache_mb': 3000,
    },
    'classes': [
        {'name': 'Water', 'description': 'Lakes, rivers', 'colour': colour(30, 100, 230)},
        {'name': 'Trees', 'description': 'Forest and woodland', 'colour': colour(0, 110, 0)},
        {'name': 'Grassland', 'description': 'Grass, pasture, meadow', 'colour': colour(160, 220, 80)},
        {'name': 'Crop', 'description': 'A field with a growing crop', 'colour': colour(240, 200, 40)},
        {'name': 'Bare field', 'description': 'Ploughed or harvested field, bare soil', 'colour': colour(170, 110, 60)},
        {'name': 'Built-up', 'description': 'Buildings, roads', 'colour': colour(220, 30, 30)},
        {'name': 'Snow', 'description': 'Snow or ice on the ground', 'colour': colour(120, 230, 240)},
        {'name': 'Cloud', 'description': 'Cloud, thick or thin', 'colour': colour(255, 255, 255, 160)},
        {'name': 'Shadow', 'description': 'Cloud shadow', 'colour': colour(90, 60, 140)},
    ],
    'views': {
        # Fixed stretches, so the dates can be compared with each other
        'RGB': {'description': 'Sentinel-2 true colour', 'type': 'image',
                'data': ['$S2.B4', '$S2.B3', '$S2.B2'], 'vmin': 0, 'vmax': 2500},
        'NIR': {'description': 'Near infrared, red, green: vegetation is red', 'type': 'image',
                'data': ['$S2.B8', '$S2.B4', '$S2.B3'], 'vmin': 0, 'vmax': 4500},
        'SWIR': {'description': 'SWIR, NIR, red', 'type': 'image',
                 'data': ['$S2.B12', '$S2.B8', '$S2.B4'], 'vmin': 0, 'vmax': 4500},
        'NDVI': {'description': 'Vegetation index', 'type': 'image',
                 'data': '($S2.B8-$S2.B4)/($S2.B8+$S2.B4+1)', 'cmap': 'RdYlGn', 'vmin': -0.2, 'vmax': 0.9},
        'Embedding': {'description': 'AlphaEarth embedding of the year, three dimensions', 'type': 'image',
                      'data': ['$AE.B16', '$AE.B57', '$AE.B58'], 'vmin': -67, 'vmax': 73},
    },
    'view_groups': {
        'default': ['RGB', 'NIR', 'Embedding'],
        'single': ['RGB'],
        'spectral': ['RGB', 'SWIR', 'NDVI'],
    },
    'segmentation': {
        'path': 'masks/{id}.png',
        'mask_encoding': 'rgb',
        'score': 'f1',
        'prioritise_unmarked_images': False,
        'unverified_threshold': 1,
        'ai_model': {'n_jobs': 4, 'n_estimators': 40},
    },
}
(OUT / 'ts-landcover.json').write_text(json.dumps(config, indent=2))
