"""Time-series projects: <location>@<date> ids, shared sources, pixel series and one model for all dates."""
import json
import os

import numpy as np
import pytest
import rasterio as rio

from iris.project import format_path, split_image_id

LOCATIONS = ['north', 'south']
DATES = ['2020-03-01', '2020-06-01', '2020-09-01']
SIZE = 32


def _write(path, bands):
    profile = dict(driver='GTiff', dtype='int16', count=len(bands), width=SIZE, height=SIZE,
                   crs='EPSG:32637', transform=rio.transform.from_origin(400000, 6100000, 10, 10))
    with rio.open(path, 'w', **profile) as file:
        file.write(np.stack(bands).astype('int16'))


@pytest.fixture(scope='module')
def ts_app(tmp_path_factory):
    """An app on a tiny time series: S2 per date (3 bands), AE per location (2 bands).

    The left half of every image is class 0 and the right half class 1 in
    the first band, so a model can learn it from a few painted pixels.
    """
    from iris import build_app

    root = tmp_path_factory.mktemp('ts')
    os.makedirs(root / 's2')
    os.makedirs(root / 'ae')
    left = np.zeros((SIZE, SIZE))
    left[:, SIZE // 2:] = 1000
    for location in LOCATIONS:
        for k, date in enumerate(DATES):
            _write(root / 's2' / f'{location}@{date}.tif', [left + k, np.full((SIZE, SIZE), k), left * 0])
        _write(root / 'ae' / f'{location}.tif', [left / 10, np.full((SIZE, SIZE), 7)])
    config = {
        'name': 'ts',
        'images': {
            'path': {'S2': 's2/{id}.tif', 'AE': 'ae/{location}.tif'},
            'timeseries': True,
        },
        'classes': [{'name': 'a', 'colour': [255, 0, 0, 255]}, {'name': 'b', 'colour': [0, 255, 0, 255]}],
        'views': {'RGB': {'type': 'image', 'data': ['$S2.B1', '$S2.B2', '$AE.B1']}},
        'segmentation': {'path': 'masks/{id}.png', 'mask_encoding': 'rgb', 'score': 'f1',
                         'ai_model': {'n_jobs': 1, 'train_ratio': 0.5, 'type': 'linear'}},
    }
    (root / 'ts.json').write_text(json.dumps(config))
    app = build_app(str(root / 'ts.json'), {'debug': False},
                    db_uri='sqlite:///' + str(root / 'iris.db'))
    app.config['TESTING'] = True
    return app


@pytest.fixture
def ts_client(ts_app):
    from iris.models import User, db

    with ts_app.app_context():
        db.drop_all()
        db.create_all()
        user = User(id=1, name='u', admin=False)
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()
        client = ts_app.test_client()
        response = client.post('/api/v1/auth/login', data=json.dumps(
            {'username': 'u', 'password': 'password123'}), content_type='application/json')
        assert response.status_code == 200
        yield client


def test_ids_split_into_location_and_date():
    assert split_image_id('north@2020-03-01') == ('north', '2020-03-01')
    assert split_image_id('plain') == ('plain', '')
    assert format_path('ae/{location}_{date}.tif', 'north@2020-03-01') == 'ae/north_2020-03-01.tif'


def test_siblings_and_order_keep_the_dates_of_a_location_together(ts_app):
    project = ts_app.extensions['iris']
    assert project.locations() == LOCATIONS
    assert project.siblings('north@2020-06-01') == [f'north@{d}' for d in DATES]
    for seed in range(5):
        order = project.image_order(seed)
        assert sorted(order) == project.image_ids
        for start in range(0, len(order), len(DATES)):
            block = order[start:start + len(DATES)]
            assert block == project.siblings(block[0])


def test_a_source_shared_by_all_dates_is_read_once(ts_app):
    project = ts_app.extensions['iris']
    first = project.get_image('north@2020-03-01', bands=['$AE.B1'])['AE']['B1']
    second = project.get_image('north@2020-09-01', bands=['$AE.B1'])['AE']['B1']
    assert first is second


def test_the_pixel_series_has_every_date_and_the_shared_bands_once(ts_client):
    response = ts_client.get('/api/v1/images/south@2020-06-01/series?x=20&y=3')
    assert response.status_code == 200
    series = response.get_json()
    assert series['dates'] == DATES
    assert series['ids'] == [f'south@{d}' for d in DATES]
    s2 = series['sources']['S2']
    assert s2['per_date'] is True
    assert s2['values'] == [[1000 + k, k, 0] for k in range(3)]
    assert series['sources']['AE'] == {'per_date': False, 'values': [100, 7]}
    assert ts_client.get('/api/v1/images/south@2020-06-01/series?x=99&y=3').status_code == 400


def test_the_image_list_says_location_and_date(ts_client):
    images = ts_client.get('/api/v1/images').get_json()['images']
    first = images[0]
    assert first['image_id'] == f"{first['location']}@{first['date']}"


def test_next_image_goes_to_the_next_location(ts_client):
    order = [i['image_id'] for i in ts_client.get('/api/v1/images').get_json()['images']]
    target = ts_client.get(f'/api/v1/images/{order[1]}/next').get_json()['image_id']
    assert target == order[len(DATES)]


def test_one_model_predicts_every_date(ts_client):
    # Painted only on the first and last date; the middle one is predicted too
    left = [y * SIZE + x for y in range(SIZE) for x in range(4)]
    right = [y * SIZE + x for y in range(SIZE) for x in range(SIZE - 4, SIZE)]
    painted = {
        f'north@{DATES[0]}': {'user_pixels': left + right, 'user_labels': [0] * len(left) + [1] * len(right)},
        f'north@{DATES[2]}': {'user_pixels': right, 'user_labels': [1] * len(right)},
    }
    response = ts_client.post('/api/v1/images/north@2020-03-01/predict-series',
                              data=json.dumps({'dates': painted}))
    assert response.status_code == 200, response.data
    body = response.get_json()
    assert body['ids'] == [f'north@{d}' for d in DATES]
    import base64
    for image_id in body['ids']:
        mask = np.frombuffer(base64.b64decode(body['masks'][image_id]), np.uint8).reshape(SIZE, SIZE)
        assert (mask[:, :SIZE // 2] == 0).all() and (mask[:, SIZE // 2:] == 1).all()
    assert body['overall_accuracy'] == 1.0
    # A date of another location is refused
    response = ts_client.post('/api/v1/images/north@2020-03-01/predict-series',
                              data=json.dumps({'dates': {f'south@{DATES[0]}': painted[f'north@{DATES[0]}']}}))
    assert response.status_code == 400
