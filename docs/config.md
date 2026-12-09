# Project file configurations

To use IRIS, you need to define a project file in JSON or YAML format. A full-working example can be found [here](../demo/cloud-segmentation.json). The following will outline each of the fields one can use to change the behaviour of IRIS. If fields are not explicitly given in a project's configuration file, then they will take the values found in the [default configuration file](../iris/default_config.json).

- [Project file configurations](#project-file-configurations)
  * [name](#name)
  * [port](#port)
  * [host](#host)
  * [images](#images)
  * [classes](#classes)
  * [views](#views)
  * [segmentation](#segmentation)
  * [chat](#chat)

## name
Optional name for this project.

<i>Example:</i>
```
"name": "cloud-segmentation"
```

## port
Set the port which IRIS is served on. Defaults to 5000.
<i>Example:</i>
```
"port": 6060
```
## host
Set the host IP address for IRIS. The default value 127.0.0.1 means IRIS will only be visible on the local machine. If you want to expose IRIS publicly as a web application, we recommend setting the host to 0.0.0.0 and adjusting your router / consulting with your network administrators accordingly.
<i>Example:</i>
```
"host": "0.0.0.0"
```

## guests
Optional, `false` by default. When `true`, the login form offers "Continue without an account", which creates a `guest-…` user that can annotate but is never an admin.

<i>Example:</i>
```
"guests": true
```

## images
A dictionary which defines the inputs. 

<i>Example:</i>
```
"images": {
      "path": "images/{id}/image.tif",
      "shape": [512, 512],
      "thumbnails": "images/{id}/thumbnail.png",
      "metadata": "images/{id}/metadata.json"
  }
```

### images : path
This hold the input path to the images. Can be either a string containing an existing path with the placeholder `{id}` or a dictionary of paths with the placeholder `{id}` (see examples below). The placeholder will be replaced by the unique id of the current image. IRIS can load standard image formats (like *png* or *tif*),  theoretically all kind of files that can be opened by GDAL/rasterio (such as *geotiff* or *vrt*) and numpy files (*npy*). The arrays inside the numpy files should have the shape HxWxC. The viewer places each image on a map, so it only shows georeferenced images (a GeoTIFF or VRT with a CRS); png and npy files can be used for the AI but are not displayed. For images with many bands, see the note on tiled, band interleaved GeoTIFFs below.

<i>Example:</i>
When you have one folder `images` containing your images in *tif* format:
```
"path": "images/{id}.tif"
```

When you have one folder `images` containing subfolders with your images in *tif* format:
```
"path": "images/{id}/image.tif"
```

When you have your data distributed over multiple files (e.g. coming from Sentinel-1 and Sentinel-2), you can use a dictionary for each file type. The keys of the dictionary are file identifiers which are important for the [views](#views) configuration.
```
"path": {
    "Sentinel1": "images/{id}/S1.tif",
    "Sentinel2": "images/{id}/S2.tif"
}
```

For images with more than four bands, use tiled, band interleaved GeoTIFFs. Otherwise IRIS reads every band to show three, about 40 times slower for 128 bands. IRIS warns when it loads such a project:
```
gdal_translate -co TILED=YES -co INTERLEAVE=BAND -co COMPRESS=ZSTD in.tif out.tif
```

### images : shape
Optional. IRIS reads the size of each image from the file, and images in
one project may differ in size. If you do give a shape it must be
`[height, width]` (numpy order) and match the first image; IRIS refuses to
start otherwise, so leaving it out is the simplest choice.
```
"shape": [384, 512]
```

### images : cache_mb
Optional. Loaded image bands are kept in memory so that switching views
or re-running the AI on an image does not read the file again. This is
the budget for that cache in megabytes, least recently used images being
dropped first. Default is `1024`; `0` turns the cache off. A file that is
rewritten on disk while IRIS is running is read again, so the cache
never serves a stale image.

<i>Example:</i>
```
"cache_mb": 4096
```

### images : timeseries
Optional, `false` by default. When `true`, every image id has the form
`<location>@<date>`, for example `55.38N_38.65E@2020-06-14`, and the
dates of one location are labelled together: the labelling page shows a
timeline of the dates, Alt and the mouse wheel step through them, and a
brush stroke held down while stepping paints every date it passed. Each
date keeps its own mask, so saving, merging and export work per date as
for any image.

Paths may use `{location}` and `{date}` besides `{id}`. The first source
must use `{id}`, since the ids are found from it. A source without `{id}`
or `{date}` is shared by all dates of a location, such as an annual
embedding:

<i>Example:</i>
```
"images": {
    "path": {
        "S2": "images/s2/{id}.tif",
        "AE": "images/ae/{location}.tif"
    },
    "timeseries": true
}
```

The `next image` button goes to the next location. The AI's `Predict
all dates` trains one model on the pixels painted on every date of the
location, each with that date's bands (and the shared ones), and
predicts every date on its own.

### images : thumbnails
Optional thumbnail files for the images. Path must contain a placeholder `{id}`. If you cannot provide any thumbnail, just leave it out or set it to `false`.

<i>Example:</i>
```
"thumbnails": "thumbnails/{id}.png"
```

### images : metadata
Optional metadata for the images. Path must contain a placeholder `{id}`. Metadata files can be in json, yaml or another text file format. json and yaml files will be parsed and made accessible via the GUI. If you cannot provide any metadata, just leave it out or set it to `false`.

<i>Example:</i>
```
"metadata": "metadata/{id}.json"
```

<i>Example for metadata file:</i>
```
{
    "spacecraft_id": "Sentinel2",
    "scene_id": "coast",
    "location": [-26.3981, 113.3077],
    "resolution": 20.0
}
```

## classes
This is a list of classes that you want to allow the user to label. Each class is represented as a dictionary with the following keys:
<ul>
    <li>*name:* Name of the class</li>
    <li>
        *description:* Further description which explains the user more about the class (e.g. why is it different from another class, etc.)
    </li>
    <li>
        *colour:* Colour for this class. Must be a list of 4 integers (RGBA) from 0 to 255.
    </li>
    <li>
        *user_colour (optional):* Colour for this class when user mask is activated in the interface. Useful for background classes which are normally transparent.
    </li>
</ul>

<i>Example:</i>
```
"classes": [
    {
        "name": "Clear",
        "description": "All clear pixels.",
        "colour": [255,255,255,0],
        "user_colour": [0,255,255,70]
    },
    {
        "name": "Cloud",
        "description": "All cloudy pixels.",
        "colour": [255,255,0,70]
    }
]
```

## views
Since this app was developed for multi-spectral satellite data (i.e. images with more than just three channels), you can decide how to present the images to the user. This option must be a dictionary where each key is the name of the view and the value another dictionary containing properties for the view:
<ul>
    <li>
        *description:* Further description which explains what the user can see in this view.
    </li>
    <li>
        *type:* Must be `image`.
    </li>
    <li>
        *data:* Can be either one string (monochrome image) or a list of three strings (rgb image). Each string must contain an expression that returns a valid band array. It can contain arithmetic (`+ - * / // % **`), single comparisons, `& | ^ ~`, the constant `PI` and calls of `max`, `min`, `mean`, `median`, `log`, `exp`, `sin`, `cos`, `edges` and `superpixels`. `$Source.B14:B77` stands for every band from 14 to 77 of a source, and `pca(...)` turns any number of bands into their first three principal components, shown as red, green and blue: `"data": "pca($AlphaEarth.B1:B64)"` with `"clip": 2` is a good way to look at an embedding. The components are fitted per image, so the same colour can mean different things in two images. Anything else (e.g. indexing, or methods such as `.clip()`) is rejected. One refers to the bands by using variable names starting with `$B`, e.g. `$B1` for the first band of the image file. If you set `image:path` to a dictionary, you need the file identifiers as prefix, i.e. `$FileIdentifier.B1` (e.g. `$Sentinel2.B1`).
    </li>
    <li>
        *cmap:* If `data` contains only one string (monochrome image), you can set a matplotlib colormap name here to render that image.
    </li>
    <li>
        *clip:* By default, bands are stretched between 0 and 1, relative to their minimum and maximum values. By setting a value for clip, you control the percentile of pixels that are saturated at 0 and 1, which can be helpful if there are some extreme pixel values that reduce the contrast in other parts of the image.
    </li>
    <li>
        *vmin/vmax* If you know the precise values you would like to clip the pixel values to, (rather than a percentile), then you can specify these with vmin and/or vmax. This cannot be used for the same view as `clip`.
    </li>
</ul>

<i>Example:</i>
```
"views": {
  "Cirrus": {
      "description": "Cirrus and high clouds are red.",
      "type": "image",
      "data": "$Sentinel2.B11**0.8*5",
      "cmap": "jet"
  },
  "Cirrus-Edges": {
      "description": "Edges in the cirrus band",
      "type": "image",
      "data": "edges($Sentinel2.B11**0.8*5)*1.5",
      "cmap": "gray"
  },
  "RGB": {
      "description": "Normal RGB image.",
      "type": "image",
      "data": ["$Sentinel2.B5", "$Sentinel2.B3", "$Sentinel2.B2"]
  },
  "Sentinel-1": {
      "description": "RGB of VH, VV and VH-VV.",
      "type": "image",
      "data": ["$Sentinel1.B1", "$Sentinel1.B2", "$Sentinel1.B1-$Sentinel1.B2"]
  },
  "Superpixels": {
      "description": "Superpixels in the panchromatic bands",
      "type": "image",
      "data": "superpixels($Sentinel2.B2+$Sentinel2.B3+$Sentinel2.B4, sigma=4, min_size=100)",
      "cmap": "jet"
  }
}
```

## view_groups
Views are displayed in groups. In the GUI of IRIS, you will be able to switch between different groups quickly.
Optional: without `view_groups`, the first three views form the `default` group.

```
"view_groups": {
      "default": ["Cirrus", "RGB"],
      "clouds": ["Cirrus"],
      "radar": ["Sentinel1"]
  }
```

## segmentation
A dictionary which defines the parameters for the segmentation mode.

### segmentation : path
This directory will contain the mask files from the segmentation. Four different mask formats are allowed: *npy*, *tif*, *png* or *jpeg*.

<i>Example:</i>
This will create a folder next to the project file called `masks` containing the mask files in *png* format.
```
"path": "masks/{id}.png"
```

### segmentation : mask_encoding
The encodings of the final masks. Can be `integer`, `binary`, `rgb` or `rgba`.
Note: not all mask formats support all encodings.

<i>Example:</i>
```
"mask_encoding": "rgb"
```

### segmentation : mask_area
Optional. By default the whole of each image can be labelled. In case you don't want to allow the user to label the complete image, you can limit the segmentation area with `[x0, y0, x1, y1]` in pixels; the same area then applies to every image.

<i>Example:</i>
```
"mask_area": [100, 100, 400, 400]
```

### segmentation : score
Defines how to measure the score achieved by the user for each mask. Can be
`f1`, `jaccard` or `accuracy`. Default is `f1`

<i>Example:</i>
```
"score": "f1"
```

### segmentation : ai_model
Settings for the per-image model behind the AI button (LightGBM or linear, see `type`),
or `false` to turn the AI off. Each user can override these in their
preferences; the project file sets the defaults. All keys are optional and
take the values in the [default configuration file](../iris/default_config.json).

- `bands`: list of band names (for example `["$Sentinel2.B2", "$Sentinel2.B3"]`)
  to train on, or `null` for all bands.
- `type`: `lightgbm` (the default; gradient-boosted trees) or `linear`
  (logistic regression on standardised features). The linear model is meant
  for embedding bands such as AlphaEarth; on raw reflectance it is usually
  worse. Each user can switch in Preferences, and the next prediction uses it.
- `linear_c`: regularisation of the linear model; smaller values give a
  simpler model. Default 1.
- `class_weight`: `null`, or `"balanced"` to weigh classes by how rarely
  they were painted.
- `train_ratio`, `max_train_pixels`: share of each class's painted pixels
  used for training, and a cap per class.
- `n_estimators`, `max_depth`, `n_leaves`: LightGBM tree parameters.
- `n_jobs`: threads LightGBM may use, 4 by default. `-1` means all cores,
  which is much slower than a few threads on machines with many cores. Users
  cannot override this one.
- `use_edge_filter`, `use_superpixels`, `use_meshgrid`, `meshgrid_cells`:
  extra per-pixel features (Sobel edges, Felzenszwalb superpixels, and the
  pixel's cell in an `RxC` grid, or `"pixelwise"` for its position).
- `suppression_threshold`, `suppression_filter_size`,
  `suppression_default_class`: after prediction, pixels whose neighbourhood
  has fewer than `suppression_threshold` percent of non-default pixels are
  set to the default class.

<i>Example:</i>
```
"ai_model": {
    "n_estimators": 20,
    "max_depth": 10,
    "n_jobs": 4
}
```

## chat
Optional. Adds a comment panel to the segmentation view, backed by
[utterances](https://utteranc.es/): each image gets a thread stored as a
GitHub issue in the repository named here. Off by default, so nothing is
posted anywhere unless a project opts in.

- `enabled`: `true` or `false`. Default `false`.
- `github_repo`: the `owner/repository` that will hold the issues. The
  utterances app must be installed on it. Required when `enabled` is
  `true`; the project config is rejected otherwise. Default `""`.
- `utterances_theme`: the widget theme, for example `github-light`,
  `github-dark` or `preferred-color-scheme`. Default `github-light`.

<i>Example:</i>
```
"chat": {
    "enabled": true,
    "github_repo": "my-org/my-labelling-project",
    "utterances_theme": "github-light"
}
```
