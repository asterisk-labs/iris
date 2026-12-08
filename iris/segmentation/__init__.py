import base64
import json
import os
import time
from datetime import datetime
from glob import glob
from os.path import basename, dirname, exists, join

import flask
import numpy as np
from scipy.ndimage import convolve
from skimage.filters import sobel
from skimage.io import imsave
from skimage.segmentation import felzenszwalb
from sklearn.metrics import accuracy_score, f1_score, jaccard_score

from iris.ml.models import get_model
from iris.ml.sampling import score, split_train_test
from iris.models import Action, User, db
from iris.ordering import previous_in_order
from iris.project import current_project
from iris.segmentation.navigation import next_image_id, user_image_order
from iris.segmentation.training import (
    feature_rows,
    image_bands,
    meshgrid_features,
    predict_in_strips,
)
from iris.user import requires_auth

# Mask value of a pixel nobody labelled yet, neither the user nor the AI
NO_LABEL = 255

segmentation_app = flask.Blueprint(
    'segmentation', __name__,
    template_folder='templates',
    static_folder='static'
)

# Import SPA blueprint
from .spa import spa_bp  # noqa: E402


def register_segmentation_blueprints(app):
    """
    Register all segmentation blueprints with the Flask app.

    IMPORTANT: Registration order matters!
    1. segmentation_app: Redirects to the next or previous image, static files
    2. spa_bp: Handles main SPA route (/segmentation/) - registered last to take precedence

    Both blueprints use /segmentation prefix but handle different route patterns.
    The SPA blueprint's / route overrides the removed segmentation_app.index route.
    """
    app.register_blueprint(segmentation_app, url_prefix="/segmentation")
    # Register SPA blueprint for main route (/segmentation/) - must be last for route precedence
    app.register_blueprint(spa_bp)

# Original index route removed - now handled by SPA blueprint
# The SPA blueprint (spa.py) handles the main /segmentation/ route

def _redirect_to(image_id):
    return flask.redirect(
        flask.url_for('segmentation_spa.segmentation_spa', image_id=image_id)
    )


def _requested_image(order):
    image_id = flask.request.args.get('image_id', order[0])
    if image_id not in order:
        flask.abort(404, 'Unknown image id!')
    return image_id


@segmentation_app.route('/next_image', methods=['GET'])
@requires_auth
def next_image():
    user, order = user_image_order()
    return _redirect_to(next_image_id(user, order, _requested_image(order)))

@segmentation_app.route('/previous_image', methods=['GET'])
@requires_auth
def previous_image():
    _, order = user_image_order()
    image_id = _requested_image(order)
    project = current_project()
    if project.timeseries:
        # The previous location, at its first date
        firsts = [i for i in order if project.siblings(i)[0] == i]
        return _redirect_to(previous_in_order(firsts, project.siblings(image_id)[0]))
    return _redirect_to(previous_in_order(order, image_id))

def get_mask_filenames(image_id, user_id=None):
    """Get final and user mask filenames"""
    project = current_project()
    final_mask = join(
        project['path'], 'segmentation', image_id,
        f'{user_id}_final.npy'
    )

    user_mask = join(
        project['path'], 'segmentation', image_id,
        f'{user_id}_user.npy'
    )

    return final_mask, user_mask

def load_final_mask(path):
    """Class of each pixel of a saved final mask, NO_LABEL where it has none

    The mask is saved with one boolean layer per class, so a pixel without a
    class has no layer set. Masks saved before NO_LABEL existed used class 0
    for that, so an untouched one (all 0 and nothing painted by the user) is
    read as unlabelled.
    """
    layers = np.load(path)
    final_mask = np.where(layers.any(axis=-1), layers.argmax(axis=-1), NO_LABEL).astype(np.uint8)
    user_mask_file = path[:-len('final.npy')] + 'user.npy'
    if not final_mask.any() and exists(user_mask_file) and not np.load(user_mask_file).any():
        final_mask[:] = NO_LABEL
    return final_mask

def read_masks(image_id, user_id):
    """Read the final and user mask"""
    final_mask_file, user_mask_file = get_mask_filenames(image_id, user_id)

    final_mask = load_final_mask(final_mask_file)
    user_mask = np.load(user_mask_file)
    return final_mask, user_mask

def compute_merged_mask(final_masks):
    """
    Compute merged mask from multiple user masks using voting system.

    Args:
        final_masks: 3D numpy array of shape (height, width, n_users) containing
                    class indices for each user's mask

    Returns:
        2D numpy array of shape (height, width) with merged class indices,
        NO_LABEL where no user labelled the pixel
    """
    # Unfortunately, there is no fast standard solution for mode in numpy or
    # scipy (scipy.stats.mode is not optimised for our case):
    classes = dict(enumerate(c for c in np.unique(final_masks) if c != NO_LABEL))
    if not classes:
        return np.full(final_masks.shape[:-1], NO_LABEL, dtype=np.uint8)
    class_votes = np.zeros((*final_masks.shape[:-1], len(classes)))

    for u in range(final_masks.shape[-1]):
        for i, klass in classes.items():
            # We collect the votes for each class for each pixel.
            # Instead of increasing by 1, we could also use the user's rank or
            # etc. to weight their mask
            class_votes[final_masks[..., u] == klass, i] += 1

    # Create the final mask out of the elements occuring the most often:
    winner_indices = np.argmax(class_votes, axis=-1)

    # Retranslate to original classes (we initialised class_votes not with the
    # original class indices):
    merged_mask = np.vectorize(classes.__getitem__, otypes=[np.uint8])(winner_indices)
    merged_mask[class_votes.max(axis=-1) == 0] = NO_LABEL

    return merged_mask


def merge_masks(image_id):
    """Combine the masks of all users to a resulting mask"""
    project = current_project()
    final_mask_paths = get_mask_filenames(image_id, user_id="*")[0]
    users, final_masks = zip(*[
        [basename(path).split('_')[0], load_final_mask(path)]
        for path in glob(final_mask_paths)
    ])
    final_masks = np.dstack(final_masks)

    # Compute merged mask using voting system
    merged_mask = compute_merged_mask(final_masks)

    # Update the database for all users
    for u, user_id in enumerate(users):
        user = User.query.get(user_id)
        if user is None:
            continue

        action = Action.query.filter_by(
                user=user, image_id=image_id, type="segmentation"
            ).first()
        if not action:
            action = Action(user=user, image_id=image_id, type="segmentation")

        if len(users) == 2:
            # Just check how much the user agrees with the other one:
            other_user = 0 if u else 1
            action.score = get_score(final_masks[..., other_user].ravel(), final_masks[..., u].ravel())
        else:
            action.score = get_score(merged_mask.ravel(), final_masks[..., u].ravel())

        action.unverified = len(users) <= project['segmentation']['unverified_threshold']

    db.session.commit()

    merged_mask = encode_mask(
        merged_mask, mode=project['segmentation']['mask_encoding']
    )
    filename = project['segmentation']['path'].format(id=image_id)
    os.makedirs(dirname(filename), exist_ok=True)
    if filename.endswith('npy'):
        np.save(filename, merged_mask, allow_pickle=False)
    else:
        imsave(filename, merged_mask, check_contrast=False)

def get_score(mask1, mask2):
    project = current_project()
    if project['segmentation']['score'] == 'jaccard':
        return round(100 * jaccard_score(mask1, mask2))
    elif project['segmentation']['score'] == 'f1':
        return round(100 * f1_score(mask1, mask2, average='macro'))
    elif project['segmentation']['score'] == 'accuracy':
        return round(100 * accuracy_score(mask1, mask2))

def encode_mask(mask, mode='binary'):
    """Encode the mask to save it on disk

    Args:
        mask: 2D integer numpy array.
        mode: Defines how to encode the mask.
            * integer: Each class will be represented by an integer (does not
                change the mask, unlabelled pixels stay NO_LABEL).
            * binary: Each class gets its own boolean layer.
            * rgb: Each class will be saved with its original RGB colour.
            * rgba: Each class will be saved with its original RGBA colour.
            Unlabelled pixels are 0 in the binary, rgb and rgba modes.

    Returns:
        Encoded numpy array.
    """
    project = current_project()
    if mode == 'integer':
        return mask.astype(np.uint8)
    elif mode == 'binary':
        n_last_dimension = len(project['classes'])
    elif mode == 'rgb':
        n_last_dimension = 3
    elif mode == 'rgba':
        n_last_dimension = 4
    else:
        raise ValueError("Unknown encoding mode:", mode)

    encoded_mask = np.zeros((*mask.shape, n_last_dimension))
    for c, klass in enumerate(project['classes']):
        if mode == 'binary':
            encoded_mask[..., c] = mask == c
        elif mode == 'rgb':
            encoded_mask[mask == c] = klass['colour'][:3]
        elif mode == 'rgba':
            encoded_mask[mask == c] = klass['colour']

    if mode == 'binary':
        return encoded_mask.astype(bool)

    return encoded_mask.astype(np.uint8)

@requires_auth
def load_mask(image_id):
    user_id = flask.session.get('user_id')

    try:
        final_mask, user_mask = read_masks(image_id, user_id)

        data = np.concatenate([final_mask.ravel(), user_mask.ravel()])
        data = np.pad(data, 1, constant_values=(254, 254))

        response = flask.make_response(
            data.astype(np.uint8).tobytes()
        )
        response.headers.set('Content-Type', 'application/octet-stream')
        # Prevent browser caching to ensure fresh mask data on each load
        response.headers.set('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
        response.headers.set('Pragma', 'no-cache')
        response.headers.set('Expires', '0')
        return response
    except Exception:
        return flask.make_response("No user mask available!", 404)

@requires_auth
def save_mask(image_id):
    project = current_project()
    user_id = flask.session.get('user_id')

    print('SAVING BY', user_id)

    t = time.time()
    data = np.frombuffer(flask.request.data, dtype=np.uint8)
    print(f'transfer time: {time.time()-t:.2f}s')

    # We will get an octet stream (uint8) from the website. It contains:
    # 0 to 1: magic start byte 254
    # 1 to mask_length: mask
    # mask_length to 2*mask_length: user mask
    # 2*mask_length + 1: magic end byte 254
    mask_width, mask_height = project.get_mask_shape(image_id)
    mask_length = mask_width * mask_height

    if len(data) != 2*mask_length + 2:
        print('Error: Octet-stream does not have the expected length!')
        print(f'Expected length: {2*mask_length + 2}, received length: {len(data)}')
        return flask.make_response("Mask does not have correct format!", 400)
    elif data[0] != 254 and data[-1] != 254:
        print('Error: Magic numbers are not correct!')
        print(f'Start number: {data[0]}, end number: {data[-1]}')
        return flask.make_response("Transferred data is not correct!", 400)

    # We get the mask in the form HxW where each element is a class id
    final_mask = data[1:mask_length+1]
    final_mask = final_mask.reshape(mask_height, mask_width)

    # The user mask denotes who classified the pixels in the mask:
    #   if true: the user classified the pixel
    #   if false: the AI classified the pixel
    user_mask = data[1+mask_length:-1].astype(bool)
    user_mask = user_mask.reshape(mask_height, mask_width)

    final_mask_file, user_mask_file = get_mask_filenames(image_id, user_id)
    os.makedirs(dirname(final_mask_file), exist_ok=True)

    final_mask = encode_mask(final_mask, mode='binary')

    np.save(final_mask_file, final_mask, allow_pickle=False)
    np.save(user_mask_file, user_mask.astype(bool), allow_pickle=False)

    # Update the database:
    user = User.query.get(user_id)
    action = Action.query\
        .filter_by(user=user, image_id=image_id, type="segmentation")\
        .first()
    if not action:
        action = Action(user=user, image_id=image_id, type="segmentation")
    action.last_modification = datetime.utcnow()
    db.session.add(action)
    db.session.commit()

    merge_masks(image_id)

    # We need this to send a successful response to the client
    return flask.make_response('Masks successfully saved!')

def image_dict_to_array(image_dict):
    if isinstance(image_dict, np.ndarray):
        return image_dict

    return np.dstack(
        [image_dict_to_array(v) for v in image_dict.values()]
    )

def _image_features(project, image_id, ai_model):
    """The per-pixel input of the model for one image: one 2D array per feature."""
    image_dict = project.get_image(image_id, bands=ai_model['bands'])
    # Only the masking area (per image: the configured area, or the whole
    # image when none is configured)
    area = project.get_mask_area(image_id)
    mask_width, mask_height = project.get_mask_shape(image_id)
    bands = [b[area[1]:area[3], area[0]:area[2]] for b in image_bands(image_dict)]

    features = list(bands)
    if ai_model['use_edge_filter']:
        features.extend(sobel(band) for band in bands)

    if ai_model['use_meshgrid']:
        features.extend(
            grid[..., 0] for grid in meshgrid_features(
                (mask_height, mask_width), ai_model['meshgrid_cells']
            )
        )

    if ai_model['use_superpixels']:
        image = np.dstack(bands)
        features.append(felzenszwalb(
            image, scale=image.shape[0]/5, sigma=4, min_size=100
        ))
    return features


def _suppress(predictions, ai_model, mask_height, mask_width):
    """Apply the suppression filter in place, if it is on."""
    if ai_model['suppression_threshold'] == 0:
        return
    other_classes = (predictions != ai_model['suppression_default_class']).astype(int)
    other_classes = other_classes.reshape(mask_height, mask_width)
    window_size = ai_model['suppression_filter_size']
    window = np.ones((window_size, window_size))
    window[window_size//2, window_size//2] = 0
    neighbourhood_ratio = convolve(
        other_classes, window, mode='constant', cval=0.5
    ) / (window_size**2 - 1)
    suppress = 100 * neighbourhood_ratio.ravel() < ai_model['suppression_threshold']
    predictions[suppress] = ai_model['suppression_default_class']


@requires_auth
def predict_mask(image_id):
    project = current_project()
    config = project.get_user_config(flask.session['user_id'])
    config = config['segmentation']
    ai_model = config['ai_model']
    mask_width, mask_height = project.get_mask_shape(image_id)

    # Every pixel the user painted; the server keeps some back to test on
    data = json.loads(flask.request.data)
    try:
        split = split_train_test(
            data['user_pixels'], data['user_labels'],
            ai_model['train_ratio'], ai_model['max_train_pixels'],
        )
        model = get_model(ai_model)
    except ValueError as error:
        return flask.make_response(str(error), 400)

    # One 2D array per feature; they are only stacked a strip at a time
    features = _image_features(project, image_id, ai_model)

    started = time.time()
    model.fit(feature_rows(features, split.train_pixels), split.train_labels)
    fit_seconds = time.time() - started

    # predict the mask for the whole image:
    predictions = predict_in_strips(model, features).astype(np.uint8)
    _suppress(predictions, ai_model, mask_height, mask_width)

    errors, metrics = score(predictions, split, len(project['classes']))
    return flask.jsonify({
        'mask': base64.b64encode(predictions.tobytes()).decode(),
        'errors': base64.b64encode(errors.tobytes()).decode(),
        **metrics,
        'model': {**model.describe(), 'n_features': len(features), 'fit_seconds': round(fit_seconds, 3)},
    })


@requires_auth
def predict_series(image_id):
    """One model for all dates of a location; every date predicted on its own.

    The body is {"dates": {image_id: {"user_pixels": [...], "user_labels":
    [...]}}}, the pixels painted on each date. Each pixel's features are its
    date's bands plus any bands shared by all dates (an annual embedding),
    so a pixel painted on several dates gives several training rows. Test
    pixels are held back per class over all dates, and the answer has a mask and an errors
    mask for every date of the location, with the scores over all of them.
    """
    project = current_project()
    if not project.timeseries:
        return flask.make_response('This project is not a time series', 400)
    ai_model = project.get_user_config(flask.session['user_id'])['segmentation']['ai_model']
    ids = project.siblings(image_id)
    painted = json.loads(flask.request.data).get('dates', {})
    unknown = set(painted) - set(ids)
    if unknown:
        return flask.make_response(f'Not dates of this location: {sorted(unknown)}', 400)
    mask_width, mask_height = project.get_mask_shape(image_id)
    n = mask_width * mask_height

    # Pool the painted pixels of all dates, as indices into the stacked dates
    offsets = {i: k * n for k, i in enumerate(ids)}
    pixels, labels = [], []
    for i, d in painted.items():
        pixels.extend(offsets[i] + int(p) for p in d['user_pixels'])
        labels.extend(d['user_labels'])
    try:
        split = split_train_test(
            pixels, labels, ai_model['train_ratio'], ai_model['max_train_pixels'],
        )
        model = get_model(ai_model)
    except ValueError as error:
        return flask.make_response(str(error), 400)

    # The training rows, date by date, so only one date's features are held
    started = time.time()
    order = np.argsort(split.train_pixels, kind='stable')
    train_pixels = np.asarray(split.train_pixels)[order]
    train_labels = np.asarray(split.train_labels)[order]
    rows = []
    for k, i in enumerate(ids):
        lo, hi = np.searchsorted(train_pixels, [k * n, (k + 1) * n])
        if hi > lo:
            features = _image_features(project, i, ai_model)
            rows.append(feature_rows(features, train_pixels[lo:hi] - k * n))
    load_seconds = time.time() - started
    started = time.time()
    model.fit(np.concatenate(rows), train_labels)
    fit_seconds = time.time() - started

    started = time.time()
    predictions = np.empty(len(ids) * n, dtype=np.uint8)
    for k, i in enumerate(ids):
        features = _image_features(project, i, ai_model)
        date_prediction = predict_in_strips(model, features).astype(np.uint8)
        _suppress(date_prediction, ai_model, mask_height, mask_width)
        predictions[k * n:(k + 1) * n] = date_prediction
    predict_seconds = time.time() - started

    errors, metrics = score(predictions, split, len(project['classes']))
    return flask.jsonify({
        'ids': ids,
        'masks': {
            i: base64.b64encode(predictions[k * n:(k + 1) * n].tobytes()).decode()
            for k, i in enumerate(ids)
        },
        'errors': {
            i: base64.b64encode(errors[k * n:(k + 1) * n].tobytes()).decode()
            for k, i in enumerate(ids)
        },
        **metrics,
        'model': {
            **model.describe(), 'n_features': len(features),
            'load_seconds': round(load_seconds, 3), 'fit_seconds': round(fit_seconds, 3),
            'predict_seconds': round(predict_seconds, 3),
        },
    })
