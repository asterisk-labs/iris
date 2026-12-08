"""Take care of holding the current project's configurations

"""
import json
import os
import re
from copy import deepcopy
from glob import glob
from numbers import Number
from os.path import basename, dirname, exists, getmtime, isabs, join, normpath, relpath

import flask
import markupsafe
import matplotlib
import numpy as np
import rasterio as rio
import yaml
from rasterio.warp import transform as warp_transform
from skimage.io import imread

from iris.expressions import evaluate, find_bands
from iris.imagecache import DEFAULT_CACHE_MB, ImageCache
from iris.ordering import seeded_order
from iris.schema import check_config, without_bing
from iris.utils import merge_deep_dicts

# RGB(A) images never warn
MAX_BANDS_ANY_LAYOUT = 4

# Separates the location from the date in the image ids of a time series,
# e.g. "55.38N_38.65E@2020-06-14"
TIME_SEPARATOR = '@'


def split_image_id(image_id):
    """(location, date) of a time-series image id; (image_id, '') without a date."""
    location, _, date = image_id.partition(TIME_SEPARATOR)
    return location, date


def format_path(template, image_id):
    """The path of one image: {id} is the whole id, {location} and {date} its parts."""
    location, date = split_image_id(image_id)
    return template.format(id=image_id, location=location, date=date)


FIX_GEOTIFF = ('gdal_translate -co TILED=YES -co INTERLEAVE=BAND '
               '-co COMPRESS=ZSTD in.tif out.tif')


def band_layout_problem(path, name=None):
    """Why reading a few bands of path is slow, or None. Only reads the header."""
    name = name or path
    lower = path.lower()
    if lower.endswith('npy'):
        array = np.load(path, mmap_mode='r', allow_pickle=False)
        if array.ndim != 3 or array.shape[-1] <= MAX_BANDS_ANY_LAYOUT:
            return None
        count = int(array.shape[-1])
        return (
            f"{count} bands stored channels last ({name}). Rendering 3 bands "
            f"reads across all {count}. A tiled, band interleaved GeoTIFF "
            "reads only the bands it needs (see docs/config.md)."
        )
    if not lower.endswith(('.tif', '.tiff', '.vrt')):
        return None
    with rio.open(path) as file:
        count = file.count
        if count <= MAX_BANDS_ANY_LAYOUT:
            return None
        interleaving = file.interleaving
        block_height, block_width = file.block_shapes[0]
        stripped = block_width == file.width and block_height < file.height
    if interleaving is not None and interleaving.name.lower() != 'band':
        layout = f"stored {interleaving.name.lower()} interleaved"
    elif stripped:
        layout = "stored in strips, not tiles"
    else:
        return None
    return (
        f"{count} bands {layout} ({name}).\n"
        f"  Rendering 3 bands will read all {count}. To fix:\n"
        f"    {FIX_GEOTIFF}"
    )


class Project:
    def __init__(self):
        # Sorted once at load and never reordered; per-user orders are
        # computed from it by iris.ordering.
        self.image_ids = None
        # Dates of each location of a time series, see _init_paths_and_files
        self._siblings = {}
        self.file = None
        self.debug = False
        # images.shape as written in the config file (None when derived)
        self.configured_shape = None
        self._shape_cache = {}
        self._corners_cache = {}
        # Band counts per image file, keyed on (path, mtime)
        self._band_count_cache = {}
        # Loaded band arrays, see iris.imagecache. Sized from images.cache_mb
        # once a config is loaded.
        self._image_cache = ImageCache.from_mb(DEFAULT_CACHE_MB)

    def load_from(self, filename):
        if not isabs(filename):
            filename = join(os.getcwd(), filename)
        self.file = filename

        if not filename.endswith('json') or filename.endswith('yaml'):
            raise Exception('[CONFIG] config file must be in JSON or YAML format!')

        # Load the project config:
        try:
            with open(filename) as stream:
                if filename.endswith('json'):
                    self.config = json.load(stream)
                elif filename.endswith('yaml'):
                    self.config = yaml.safe_load(stream)
        except Exception as error:
            raise Exception('[CONFIG] Error in config file: '+ str(error)) from error

        # Load default config:
        with open(join(dirname(__file__), "default_config.json")) as stream:
            self.config = merge_deep_dicts(
                json.load(stream), self.config
            )

        if 'name' not in self.config:
            self.config['name'] = ".".join(basename(filename).split(".")[:-1])

        # Normalise images.path: if a single string was provided in the
        # project JSON, convert it into a dictionary so downstream code that
        # expects a mapping will work consistently (use key 'pictures').
        try:
            if 'images' in self.config and isinstance(self.config['images'].get('path', None), str):
                self.config['images']['path'] = { 'pictures': self.config['images']['path'] }
        except Exception as e:
            # Non-fatal; leave config as-is on error
            print(f"Warning: Failed to normalize images.path: {e}")

        # An existing project may break a rule that was not checked before, so
        # say what is wrong rather than refuse to load it.
        errors, warnings = check_config(self.config)
        for message in errors + warnings:
            print(f'Warning: {basename(filename)}: {message}')
        self.config, _ = without_bing(self.config)

        self._init_paths_and_files(filename)

        # A reload may point at different images: start the caches afresh,
        # sized from the new config.
        self._shape_cache = {}
        self._corners_cache = {}
        self._band_count_cache = {}
        self._image_cache = ImageCache.from_mb(
            self.config['images'].get('cache_mb', DEFAULT_CACHE_MB)
        )

        self._init_image_shape()
        self._check_band_layout()

        if self.segmentation:
            # mask_area is optional; without it the whole image is the mask
            # area, per image (images may differ in size).
            area = self['segmentation'].get('mask_area')
            if area is not None:
                self._check_mask_area(area)
            self.config['segmentation']['mask_area'] = area
            self.config['segmentation']['mask_shape'] = \
                self.get_mask_shape(self.image_ids[0])

            format = basename(self['segmentation']['path']).split('.')[-1].lower()
            encodings = {
                'npy': ['integer', 'binary', 'rgb', 'rgba'],
                'tif': ['integer', 'rgb', 'rgba'],
                'png': ['integer', 'rgb', 'rgba'],
                'jpg': ['rgb'],
                'jpeg': ['rgb'],
            }

            if format not in encodings:
                raise Exception(
                    f"Unknown format for mask: '{format}'! Allowed are: "
                    + ",".join(encodings)
                )
            encoding = self['segmentation']['mask_encoding']
            if encoding not in encodings[format]:
                raise Exception(
                    f"Mask format '{format}' does not allow '{encoding}' encoding! Allowed are: "
                    + ",".join(encodings[format])
                )

            if self['segmentation']['score'] not in ['f1', 'jaccard', 'accuracy']:
                raise Exception('Unknown segmentation score!', self['segmentation']['score'])

        # Make sure the HTML is understood in the descriptions:
        for name, view in self.config['views'].items():
            view['name'] = name
            view['description'] = markupsafe.Markup(
                view.get('description', view['name'])
            )
            view['stretch'] = view.get('stretch', 'linear')
            if 'data' in view and isinstance(view['data'], str):
                # a single channel image:
                view['data'] = [view['data']]
                view['cmap'] = view.get('cmap', 'jet')

        self._normalise_classes(self.config)
        if 'segmentation' in self.config:
            self._normalise_classes(self['segmentation'])

        if "host" not in self.config:
            self['host'] = '127.0.0.1'
        if "port" not in self.config:
            self['port'] = 5000
        if "debug" not in self.config:
            self['debug'] = False

    def __getitem__(self, key):
        return self.config[key]

    def __setitem__(self, key, value):
        self.config[key] = value

    def _normalise_classes(self, data):
        if "classes" not in data:
            return

        for klass in data['classes']:
            klass['css_colour'] = f'rgba({str(klass["colour"])[1:-1]})'

    def _init_paths_and_files(self, filename):
        default_path = join(dirname(filename), self.config['name']+'.iris')
        if 'path' not in self.config:
            self.config['path'] = default_path
        else:
            self.config['path'] = self.make_absolute(self.config['path'])
            # Until November 2026 a configured path was ignored (the check
            # above compared the Project object with the config keys), so
            # projects that set one may have data in the default folder.
            if (normpath(self.config['path']) != normpath(default_path)
                    and exists(default_path)):
                print(
                    f"[CONFIG] Warning: using path '{self.config['path']}' "
                    f"from the project file, but '{default_path}' also "
                    "exists. Masks, user configs and the database are read "
                    "from the configured path; move the folder if the "
                    "default one holds your data."
                )

        # Where the merged masks of all users go, unless the project says
        if 'segmentation' in self.config and not self['segmentation'].get('path'):
            self.config['segmentation']['path'] = join(
                self['path'], 'segmentation', '{id}', 'mask.png'
            )

        # create the project path and the user configuration path
        os.makedirs(self['path'], exist_ok=True)
        os.makedirs(join(self['path'], 'user_config'), exist_ok=True)

        # Make all paths absolute:
        self['images']['path'] = self.make_absolute(self['images']['path'])
        self['images']['thumbnails'] = self.make_absolute(
            self['images'].get('thumbnails', False)
        )
        self['images']['metadata'] = self.make_absolute(
            self['images'].get('metadata', False)
        )
        if self.segmentation:
            self['segmentation']['path'] = self.make_absolute(
                self['segmentation']['path']
            )

        if isinstance(self['images']['path'], dict):
            image_paths = list(self['images']['path'].values())[0]
        else:
            image_paths = self['images']['path']

        # We will need to extract the image id by using regex. Compile it here
        # to get a better perfomance:
        before, id_str, after = image_paths.partition("{id}")
        if not id_str:
            raise Exception('[CONFIG] images:path must contain exactly one placeholder "{id}"!')
        escaped_path = re.escape(before)
        escaped_path += "(?P<id>.+)"
        escaped_path += re.escape(after)
        regex_images = re.compile(escaped_path)

        images = glob(image_paths.format(id="*"))
        if not images:
            raise Exception(
                f"[CONFIG] No images found in '{image_paths.format(id='*')}'.\n"
                "Did you set images:path to a valid, existing path?")

        try:
            self.image_ids = sorted([
                regex_images.match(image_path).groups()[0]
                for image_path in images
            ])
        except Exception as err:
            raise Exception(
                f'[ERROR] Could not extract id\nfrom path"{image_paths}"\nwith regex "{regex_images}"!'
            ) from err

        # A time series: ids are <location>@<date>, and the dates of one
        # location are its siblings, in date order.
        self._siblings = {}
        if self.timeseries:
            undated = [i for i in self.image_ids if TIME_SEPARATOR not in i]
            if undated:
                raise Exception(
                    f"[CONFIG] images.timeseries is on, so every image id must be "
                    f"<location>{TIME_SEPARATOR}<date>; '{undated[0]}' has no "
                    f"'{TIME_SEPARATOR}'."
                )
            for image_id in self.image_ids:
                self._siblings.setdefault(split_image_id(image_id)[0], []).append(image_id)

    @property
    def timeseries(self):
        return bool(self.config['images'].get('timeseries'))

    def locations(self):
        """The locations of a time series, sorted."""
        return sorted(self._siblings)

    def siblings(self, image_id):
        """The ids of all dates of the image's location in date order, or [image_id]."""
        return self._siblings.get(split_image_id(image_id)[0], [image_id])


    def make_absolute(self, path):
        """Make path absolute relatively from project path"""
        if isinstance(path, dict):
            return {
                k: self.make_absolute(v)
                for k, v in path.items()
            }
        elif isinstance(path, list):
            return list(map(self.make_absolute, path))

        if not path or isabs(path):
            return path
        else:
            return normpath(join(dirname(self.file), path))

    @property
    def segmentation(self):
        return 'path' in self.config.get('segmentation', [])

    def _init_image_shape(self):
        """Derive images.shape from the first image and check any configured value.

        `images.shape` in the config is optional. When present it must be
        `[height, width]` (numpy order) and match the first image; the
        value kept in `self.config` is always the derived `[height, width]`.
        """
        self._shape_cache = {}
        configured = self.config['images'].get('shape')
        self.configured_shape = list(configured) if configured else None
        try:
            height, width = self.get_image_shape(self.image_ids[0])
        except Exception as error:
            if configured:
                # Unreadable first image but a shape was given: trust it,
                # the error will surface when the image is rendered.
                print(f"Warning: could not read the size of image "
                      f"'{self.image_ids[0]}' ({error}); using images.shape")
                height, width = int(configured[0]), int(configured[1])
                self._shape_cache[self.image_ids[0]] = (height, width)
            else:
                raise Exception(
                    f"[CONFIG] Could not read image '{self.image_ids[0]}' to "
                    f"determine images.shape: {error}"
                ) from error
        if configured:
            conf = [int(configured[0]), int(configured[1])]
            if conf != [height, width]:
                hint = ''
                if conf == [width, height]:
                    hint = (' It looks like [width, height]; images.shape is'
                            ' [height, width], and may simply be left out.')
                raise Exception(
                    f"[CONFIG] images.shape {conf} does not match the first "
                    f"image '{self.image_ids[0]}', which is "
                    f"[{height}, {width}] (height, width).{hint}"
                )
        self.config['images']['shape'] = [height, width]

    def _check_band_layout(self):
        """Check the first image of each source."""
        paths = self.get_image_path(self.image_ids[0])
        if not isinstance(paths, dict):
            paths = {'pictures': paths}
        for source, path in paths.items():
            try:
                problem = band_layout_problem(path, relpath(path, dirname(self.file)))
            except Exception:
                continue
            if problem:
                print(f"Warning: {source}: {problem}")

    def _check_mask_area(self, area):
        if (not isinstance(area, (list, tuple)) or len(area) != 4
                or area[2] <= area[0] or area[3] <= area[1]):
            raise Exception(
                '[CONFIG] segmentation.mask_area must be [x0, y0, x1, y1] '
                f'with x1 > x0 and y1 > y0, got {area}'
            )

    def get_image_shape(self, image_id):
        """(height, width) of an image, read from the file header and cached."""
        if image_id in self._shape_cache:
            return self._shape_cache[image_id]
        path = self.get_image_path(image_id)
        if isinstance(path, dict):
            path = list(path.values())[0]
        lower = path.lower()
        if lower.endswith('npy'):
            array = np.load(path, mmap_mode='r', allow_pickle=False)
            shape = (int(array.shape[0]), int(array.shape[1]))
        elif lower.endswith(('.tif', '.tiff', '.vrt')):
            with rio.open(path) as file:
                shape = (int(file.height), int(file.width))
        else:
            array = imread(path)
            shape = (int(array.shape[0]), int(array.shape[1]))
        self._shape_cache[image_id] = shape
        return shape

    def count_image_bands(self, filename):
        """Number of bands in one image file, read from its header.

        Cached per (path, mtime). npy files are memory-mapped so only the
        header is touched; GDAL formats come from the dataset metadata.
        Other formats fall back to reading the image.
        """
        key = (filename, getmtime(filename))
        if key in self._band_count_cache:
            return self._band_count_cache[key]
        lower = filename.lower()
        if lower.endswith('npy'):
            array = np.load(filename, mmap_mode='r', allow_pickle=False)
            count = 1 if array.ndim == 2 else int(array.shape[-1])
        elif lower.endswith(('.tif', '.tiff', '.vrt')):
            with rio.open(filename) as file:
                count = int(file.count)
        else:
            array = imread(filename)
            count = 1 if array.ndim == 2 else int(array.shape[-1])
        self._band_count_cache[key] = count
        return count

    def get_mask_area(self, image_id):
        """[x0, y0, x1, y1] of the mask area for an image.

        The configured `segmentation.mask_area` when set, otherwise the
        whole image.
        """
        area = self.config.get('segmentation', {}).get('mask_area')
        if area is not None:
            return list(area)
        height, width = self.get_image_shape(image_id)
        return [0, 0, width, height]

    def get_mask_shape(self, image_id):
        """(width, height) of the mask for an image."""
        x0, y0, x1, y1 = self.get_mask_area(image_id)
        return (x1 - x0, y1 - y0)

    def _image_georef(self, image_id):
        """CRS and transform of the image, from the first source with a CRS, or (None, None)."""
        paths = self.get_image_path(image_id)
        if not isinstance(paths, dict):
            paths = {'pictures': paths}
        for path in paths.values():
            if not path.lower().endswith(('.tif', '.tiff', '.vrt')):
                continue
            with rio.open(path) as file:
                if file.crs is not None:
                    return file.crs, file.transform
        return None, None

    def get_georef(self, image_id):
        """CRS and transform of the mask, from the first source with a CRS, or (None, None)."""
        crs, transform = self._image_georef(image_id)
        if crs is None:
            return None, None
        x0, y0, _, _ = self.get_mask_area(image_id)
        return crs, transform * rio.transform.Affine.translation(x0, y0)

    def get_corners(self, image_id):
        """[lon, lat] of the image corners, clockwise from the top left, or None without a CRS.

        The map views place the image between these corners.
        """
        if image_id not in self._corners_cache:
            crs, transform = self._image_georef(image_id)
            corners = None
            if crs is not None:
                height, width = self.get_image_shape(image_id)
                pixels = [(0, 0), (width, 0), (width, height), (0, height)]
                xs, ys = zip(*(transform * pixel for pixel in pixels), strict=True)
                lons, lats = warp_transform(crs, 'EPSG:4326', xs, ys)
                corners = [[lon, lat] for lon, lat in zip(lons, lats, strict=True)]
            self._corners_cache[image_id] = corners
        return self._corners_cache[image_id]

    def image_order(self, seed):
        """The image ids in the order a user with this seed sees them.

        In a time series the locations are shuffled and the dates of each
        stay together, in date order.
        """
        if self.timeseries:
            return [
                image_id
                for location in seeded_order(self.locations(), seed)
                for image_id in self._siblings[location]
            ]
        return seeded_order(self.image_ids, seed)

    def get_start_image_id(self, seed=0):
        return self.image_order(seed)[0]

    def load_image(self, filename, bands=None):
        """Load image from file

        Args:
            filename:
            bands: Defines which bands to load from file. Must be a list of
                names starting with $, e.g. "$B1" or "$Sentinel2.B1"

        Returns:
            Returns a dictionary with the band names as keys and band array as
            value.
        """
        # The user uses band identifiers (like 'B1', etc):
        if bands is not None:
            bands = [int(s.replace("$B", ""))-1 for s in bands]

        if filename.lower().endswith('npy'):
            array = np.load(filename, mmap_mode='r', allow_pickle=False)
            if bands is not None:
                array = array[..., bands]
        elif filename.lower().endswith(('.tif', '.tiff', '.vrt')):
            # Let GDAL decode compressed tiles on all cores: a 64-band zstd
            # tile went from 1.2 s to 0.04 s with this.
            with rio.Env(GDAL_NUM_THREADS='ALL_CPUS'), rio.open(filename) as file:
                if bands is not None:
                    rio_bands = [b + 1 for b in bands]
                    array = file.read(rio_bands)
                else:
                    array = file.read()
                array = np.moveaxis(array, 0, -1)
        else:
            array = imread(filename)
            if len(array.shape) == 2:
                array = array[:,:,np.newaxis]
            if bands is not None:
                array = array[..., bands]

        if bands is None:
            bands = list(range(array.shape[-1]))

        data = {
            f"B{b+1}": array[..., i]
            for i, b in enumerate(bands)
        }
        return data

    def _load_image_cached(self, image_id, source, filename, bands):
        """load_image through the image cache.

        Keyed on the file, the exact band selection and the file's mtime,
        so a rewritten file is read again, and a file that several images
        share (the embedding of a year in a time series) is read once. The
        returned arrays are shared and read-only; copy before writing.
        """
        key = (
            filename,
            None if bands is None else tuple(bands),
            getmtime(filename),
        )
        return self._image_cache.get_or_load(
            key, lambda: self.load_image(filename, bands=bands)
        )

    def get_image(self, image_id, bands=None):
        """Get the image data as dictionary

        Args:
            image_id: Id of the image as string.
            bands: Bands of the image file (or files) to select, e.g. "$B1" or
                "$Sentinel2.B1".

        Returns:
            A dict with bands. The keys are either "$B1"..."$Bn" or
            "$FileIdentifier.B1". The arrays come from the image cache and
            are read-only.
        """

        if isinstance(self['images']['path'], dict):
            data = {}
            for file_id, filename in self['images']['path'].items():
                if bands is None:
                    file_bands = None
                else:
                    file_bands = [
                        band.replace(file_id+'.', '')
                        for band in bands
                        if band.startswith('$'+file_id+'.')
                    ]
                    if not file_bands:
                        continue

                image = self._load_image_cached(
                    image_id, file_id, format_path(filename, image_id),
                    file_bands
                )
                data[file_id] = image
        else:
            data = self._load_image_cached(
                image_id, None, format_path(self['images']['path'], image_id),
                bands
            )
            data = {
                '$'+key: value
                for key, value in data.items()
            }

        return data

    def get_image_bands(self, image_id):
        """Band names of an image, "$B1".."$Bn" or "$File.B1".., from the
        file headers; no pixels are read."""
        path = self.get_image_path(image_id)
        if isinstance(path, dict):
            bands = []
            for file_id, filename in path.items():
                count = self.count_image_bands(filename)
                bands.extend(f'${file_id}.B{i+1}' for i in range(count))
            return bands
        count = self.count_image_bands(path)
        return [f'$B{i+1}' for i in range(count)]

    def get_image_path(self, image_id):
        if isinstance(self['images']['path'], dict):
            return {
                k: format_path(v, image_id)
                for k, v in self['images']['path'].items()
            }
        else:
            return format_path(self['images']['path'], image_id)

    def render_image(self, image_id, view):
        # Find all required variables
        bands = find_bands(view['data'])
        image = self.get_image(image_id, bands=bands)
        rgb_bands = [evaluate(expression, image) for expression in view['data']]
        # One expression giving three channels (e.g. pca) is an RGB image
        three = len(rgb_bands) == 1 and np.ndim(rgb_bands[0]) == 3 and np.shape(rgb_bands[0])[-1] == 3
        if three:
            rgb_bands = [rgb_bands[0][..., i] for i in range(3)]

        # Broadcast (single numbers are converted to an array with the size of
        # this image)
        shapes = [b.shape[:2] for b in rgb_bands if isinstance(b, np.ndarray)]
        shape = shapes[0] if shapes else self.get_image_shape(image_id)
        for i, band in enumerate(rgb_bands):
            if isinstance(band, Number):
                band = np.full(shape, band, dtype=float)

            rgb_bands[i] = band

        # Stretch between 0->1, with percentile clip if specified in view
        if 'clip' in view:
            if 'vmin' in view or 'vmax' in view:
                raise ValueError("Cannot specify both 'clip' and 'vmin'/'vmax' in view")
            clip = float(view['clip'])
            def linear_scale(z):
                return np.clip(
                            (z - np.percentile(z,clip))/(np.percentile(z,100-clip)-np.percentile(z,clip)),
                            0,
                            1
                            )
        elif 'vmin' in view or 'vmax' in view:
            if 'vmin' in view and 'vmax' in view:
                def linear_scale(z):
                    return np.clip((z - view['vmin'])/(view['vmax']-view['vmin']), 0, 1)
            elif 'vmin' in view:
                def linear_scale(z):
                    return np.clip((z - view['vmin'])/(z.max()-view['vmin']), 0, 1)
            elif 'vmax' in view:
                def linear_scale(z):
                    return np.clip((z - z.min())/(view['vmax']-z.min()), 0, 1)
        else:
            def linear_scale(z):
                return (z - z.min())/(z.max()-z.min())
        rgb_bands = list(map(linear_scale, rgb_bands))

        if len(rgb_bands) == 1 and not three:
            # matplotlib.colormaps raises KeyError on an unknown name where
            # cm.get_cmap (gone in Matplotlib 3.11) raised ValueError
            rgb_bands = matplotlib.colormaps[view['cmap']](rgb_bands)[..., :3]

        rgb_bands = np.dstack(rgb_bands)
        return (255*rgb_bands).astype('uint8')

    def pixel_series(self, image_id, x, y):
        """Every band of every source at one pixel, for each date of the image's location.

        Returns {"ids": [...], "dates": [...], "sources": {source: {"per_date":
        bool, "values": ...}}}. A source whose path depends on the date gives
        one list of band values per date; one shared by all dates (no {id}
        or {date} in its path) gives a single list.

        With the image cache on, every band of each file is loaded into it
        once (the first pixel of a location takes a second or two) and later
        pixels are read from memory. With the cache off only 1 x 1 windows
        are read, which takes some 10 ms a file.
        """
        ids = self.siblings(image_id)
        paths = self['images']['path']
        if not isinstance(paths, dict):
            paths = {'pictures': paths}
        sources = {}
        for source, template in paths.items():
            per_date = '{id}' in template or '{date}' in template
            some = ids if per_date else ids[:1]
            if self._image_cache.max_bytes > 0:
                values = [
                    [float(band[y, x]) for band in
                     self._load_image_cached(i, source, format_path(template, i), None).values()]
                    for i in some
                ]
            else:
                values = [self._read_pixel(format_path(template, i), x, y) for i in some]
            sources[source] = {
                'per_date': per_date,
                'values': values if per_date else values[0],
            }
        return {
            'ids': ids,
            'dates': [split_image_id(i)[1] for i in ids],
            'sources': sources,
        }

    def _read_pixel(self, filename, x, y):
        """All bands of one file at pixel (x, y), as floats."""
        lower = filename.lower()
        if lower.endswith(('.tif', '.tiff', '.vrt')):
            with rio.open(filename) as file:
                window = rio.windows.Window(x, y, 1, 1)
                return [float(v) for v in file.read(window=window)[:, 0, 0]]
        image = self.load_image(filename)
        return [float(band[y, x]) for band in image.values()]

    def get_metadata(self, image_id):
        filename = self['images'].get('metadata', False)
        if not filename:
            return {}

        filename = format_path(filename, image_id)

        with open(filename) as stream:
            if filename.endswith('json'):
                metadata = json.load(stream)
            elif filename.endswith('yaml'):
                metadata = yaml.safe_load(stream)
            else:
                return {"__body__": stream.read()}

        return metadata

    def get_thumbnail(self, image_id):
        filename = self['images'].get('thumbnails', False)
        if not filename:
            return None

        return imread(format_path(filename, image_id))

    def get_user_config(self, user_id):
        filename = join(self['path'], 'user_config', f'{user_id}.json')
        config = deepcopy(self.config)

        # Only if the user config is newer the system's config file, we use it
        # for updates:
        if exists(filename) and getmtime(self.file) <= getmtime(filename):
            with open(filename) as stream:
                user_config = json.load(stream)

            config = merge_deep_dicts(config, user_config)
            # Actually, it would be a security risk to allow some options to be
            # set by the user (or by a potential attacker):
            config['images'] = deepcopy(self.config['images'])
            config['views'] = deepcopy(self.config['views'])
            # Threads are the server's to give out, and preferences saved by
            # earlier versions hold a copy of the old default (-1, all cores)
            ai_model = self.config['segmentation'].get('ai_model')
            if ai_model and config['segmentation'].get('ai_model'):
                config['segmentation']['ai_model']['n_jobs'] = ai_model.get('n_jobs', 4)
            if "path" in self.config['segmentation']:
                config['segmentation']['path'] = self.config['segmentation']['path']

        return config

    def save_user_config(self, user_id, user_config):
        filename = join(self['path'], 'user_config', f'{user_id}.json')

        with open(filename, 'w') as stream:
            json.dump(user_config, stream)


def current_project() -> Project:
    """The project of the app handling the current request or CLI command.

    `create_app` builds one Project per app and keeps it in
    `app.extensions['iris']`; there is no module-level project.
    """
    return flask.current_app.extensions['iris']
