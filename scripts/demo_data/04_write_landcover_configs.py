import json
from pathlib import Path

T = str(Path(__file__).parent / 'work')  # intermediate files; git-ignored
Path(T).mkdir(exist_ok=True)

OUT = Path('/home/ali/projects/iris/ae-landcover')
dims = json.load(open(f'{T}/ae_dims.json'))


def b(n):
    return f'$cube.B{n}'


ae = [b(14 + d) for d in dims['dims']]
config = {
    'host': '127.0.0.1',
    'images': {'path': {'cube': 'images/{id}/cube.tif'}, 'shape': [1024, 1024],
               'thumbnails': 'images/{id}/thumbnail.png', 'metadata': 'images/{id}/metadata.json'},
    'classes': [
        {'name': 'Unlabelled', 'description': 'Not yet labelled', 'colour': [255, 255, 255, 0], 'user_colour': [0, 0, 0, 0]},
        {'name': 'Water', 'description': 'Lakes, rivers, sea', 'colour': [30, 100, 230, 120]},
        {'name': 'Trees', 'description': 'Forest and woodland', 'colour': [0, 110, 0, 120]},
        {'name': 'Grassland', 'description': 'Grass, pasture, meadow, shrubs', 'colour': [180, 230, 80, 120]},
        {'name': 'Cropland', 'description': 'Fields, including bare fields between crops', 'colour': [240, 200, 40, 120]},
        {'name': 'Built-up', 'description': 'Buildings, roads, other paved ground', 'colour': [220, 30, 30, 120]},
        {'name': 'Bare', 'description': 'Bare soil, sand, rock', 'colour': [170, 120, 80, 120]},
    ],
    'views': {
        'RGB': {'type': 'image', 'description': 'Sentinel-2 true colour', 'data': [b(4), b(3), b(2)], 'vmin': 0, 'vmax': 2500},
        'NIR': {'type': 'image', 'description': 'Sentinel-2 near infrared, red, green: vegetation is red',
                'data': [b(8), b(4), b(3)], 'vmin': 0, 'vmax': 4500},
        'SWIR': {'type': 'image', 'description': 'Sentinel-2 SWIR, NIR, red', 'data': [b(13), b(8), b(4)], 'vmin': 0, 'vmax': 4500},
        'NDVI': {'type': 'image', 'description': 'Vegetation index',
                 'data': f'({b(8)}-{b(4)})/({b(8)}+{b(4)}+1)', 'cmap': 'RdYlGn', 'vmin': -0.2, 'vmax': 0.9},
        'Embedding': {'type': 'image', 'description': 'Three AlphaEarth embedding dimensions as red, green, blue',
                      'data': ae, 'vmin': dims['lo'], 'vmax': dims['hi']},
    },
    'view_groups': {'default': ['RGB', 'Embedding', 'NIR'], 'spectral': ['RGB', 'SWIR', 'NDVI'], 'single': ['RGB']},
    'segmentation': {'path': 'masks/{id}.png', 'mask_encoding': 'rgb', 'score': 'f1',
                     'prioritise_unmarked_images': True, 'unverified_threshold': 1},
}
for name, port in (('landcover-handoff', 5061), ('landcover-latest', 5062)):
    c = dict(config, name=name, port=port)
    c['segmentation'] = dict(config['segmentation'], path=f'masks-{name}/{{id}}.png')
    (OUT / f'{name}.json').write_text(json.dumps(c, indent=2))
print(ae, dims)
