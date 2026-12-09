# Time-series viewer and temporal labelling: brief

Brief for T1.2.3 of `docs/agents/IMPLEMENTATION_PLAN.md`, written 2026-11-30
for a prototyping run. The run is meant to find out what is worth building,
with Ali deciding features, UI and data model as it goes. Expect to propose
options and build small working versions, rather than follow a fixed spec.

## What is asked for

The proposal lists, under T1.2: "Time-series aware viewer and temporal
classification mode, using annualized embedding products such as
AlphaEarth". Nothing more specific is agreed. Two readings that need not
exclude each other:

- **Viewer:** see one place at several dates while labelling one of them,
  for example the date before and after, or the full run of years.
- **Temporal labelling:** labels that belong to a place over time, so a
  user can mark what changed and when, not only what a single image shows.

The mid-term review (MS1) was planned for about 2026-12-01 and expects T1.2.
Check with Ali what has to be shown and when.

## Questions to settle with Ali early

1. **What is labelled.** A class per pixel at every date, a class per pixel
   plus the dates where it changes, or change itself (from class, to class,
   when)?
2. **How change is stored.** See the options below. This decides most of
   the backend, the AI and the export.
3. **What the AI predicts.** One model per date, as now? One model over all
   dates with time as a feature? A model that predicts change from the
   difference between two dates' embeddings?
4. **The unit of navigation.** Does "next image" go to the next place, or the
   next date of the same place?
5. **Which data drives it.** Annual AlphaEarth embeddings (one value a year),
   dense Sentinel-2 dates (one every few days, many cloudy), or both.

### Representing change

**Dense: a mask per date.** Every date is a full mask, as every image is
today. It is simple, and today's saving, merging, scoring and export work
unchanged if each date is its own image (the plan's earlier sketch: ids of
the form `<place>@<date>`). The cost: labelling twenty dates is twenty
masks, mostly identical, and nothing ties a pixel's history together, so
"this field became built-up in 2021" has to be inferred from differences.

**Sparse: a base mask plus a log of changes.** One full mask for the first
date, then for each later date only the pixels that changed (pixel, date,
new class), or a per-pixel list of (date, class) intervals. It matches how
land cover actually changes (rarely) and makes "show me what changed" and
"propagate my label forward until the next change" natural. The cost: the
mask is no longer one array per user per image, so `MaskDocument`, undo,
saving, `merge_masks`, agreement scores, the AI's training pixels and the
GeoTIFF export all need a temporal form. A dense mask for any date has to be
reconstructed by replaying the log.

**A middle way.** Keep dense masks per date on disk, so everything
downstream keeps working, but give the UI a "propagate to later dates"
brush, and derive the change log from the masks when it is needed (for
display, export or a change model). That costs some storage and gives up
"one source of truth for a change", but it is the quickest to prototype.

Whichever is chosen, decide early how users disagree: the merged mask and
the agreement score are per image today (`merge_masks` in
`iris/segmentation/__init__.py`).

## How the code works today

- **Images.** `images.path` is a template with `{id}`, or a dict of such
  templates, one per source (`{"S2": "images/{id}/s2.tif", "AE": ...}`). The
  ids are found by globbing the first template (`Project._init_paths_and_files`
  in `iris/project.py`). There is no notion of time; one id is one image.
- **Bands and views.** `Project.get_image(id, bands)` returns
  `{source: {"B1": array, ...}}`, cached by `iris/imagecache.py` (1 GB by
  default, `images.cache_mb`). A view is a list of expressions
  (`iris/expressions.py`), rendered server-side to a PNG at
  `/api/v1/images/<id>/views/<view>`. `pca($AE.B1:B64)` gives a false colour
  view of embeddings.
- **The viewer.** Each view is a MapLibre map (`MapView.tsx`); all maps share
  one camera, so several views of different dates would pan and zoom
  together for free. Images must be georeferenced: the corners come from
  `Project.get_corners`, sent in the image list (`/api/v1/images`).
- **Masks.** In the browser, `MaskDocument` holds `final` (class per pixel,
  255 for unlabelled), `user` (1 where painted) and `errors` for one image.
  Undo keeps up to 30 full copies (`src/segmentation/mask/history.ts`; see
  the memory note in `bugs.md`). Saving sends the bytes
  `254 | final | user | 254`; the server writes
  `<project>.iris/segmentation/<id>/<user>_final.npy` and `_user.npy`, updates
  the user's `Action` row (one per user and image) and writes the merged
  mask to `segmentation.path`.
- **AI.** `POST /api/v1/images/<id>/predict` takes the painted pixels of one
  image, splits them, trains LightGBM or a linear model on that image's
  bands and returns JSON (`iris/ml/`, PR #31). Bands from other dates could
  be added as features of the same image without changing this.
- **Order.** `iris/ordering.py` decides "next image" per user; the image list
  in the browser follows it.

## Data on cirrus

Read from `/data` and `/mnt/raid`; never write there (see `~/.claude/CLAUDE.md`).
The disk was 97% full on 2026-11-24, so ask before downloading or writing
anything large.

- **Sentinel-2 L1C**, `/mnt/raid/data/s2get/Sentinel-2/MSI/L1C/<year>/<month>/<day>/*.SAFE`:
  18686 scenes over 670 tiles. Some tiles have dense series, for example
  37UDB, 37UCB and 37VCC with over 2000 scenes each from 2015 to 2026
  (around 220 a year, including reprocessed duplicates). Cloud cover is in
  each `MTD_MSIL1C.xml`.
- **AlphaEarth**, `/data/AE-samples/` (see its README): annual 64-band
  embeddings, 2017 to 2025, as 1024 × 1024 chips. Only part of the chip
  shards are downloaded, and only 407 places have local chips for two or
  three years; none has more. A real annual series needs more data from the
  public Source Cooperative bucket named in that README. Ask Ali first.
- **Existing test projects**, outside git, built with `scripts/demo_data/`:
  `/home/ali/projects/iris/ae-landcover/` (ten 77-band cubes: 13 Sentinel-2
  bands and 64 AlphaEarth bands of the same year, land-cover classes) and
  `/home/ali/projects/iris/s2-cloud-test/` (ten Sentinel-2 crops, cloud
  classes). Both are single-date.

## Suggested way of working

- Start from `overhaul` once #31 is merged (it carries the PCA views and the
  model choice); otherwise from the `t1.1.1-2-models` branch. Keep the work
  on one draft PR.
- Build a small multi-date test project first, for example one 37UDB
  location at 6 to 10 clear dates across several years, plus AlphaEarth
  where it exists. Put new demo-building scripts in `scripts/demo_data/` and
  outputs in a git-ignored folder, not in `/data`.
- Put each option in front of Ali as something that runs: a viewer with a
  date slider or linked maps of two dates first, then one storage model
  behind it, rather than all of them on paper.
- New project config keys go through `iris/schema.py` and `docs/config.md`.
  The plan's feature flags (T1.3.4) do not exist yet; a `timeseries` key
  that is off by default would keep old projects unchanged.

## Prototype, 2026-12-08 (branch `t1.2.3-timeseries`)

The first working version takes the dense option: every date is its own
image with its own mask, so saving, merging, scores and export are
unchanged. Ali asked for a sweep mode for painting across dates, a panel
with each pixel's values over time, and an annual AlphaEarth embedding used
alongside each Sentinel-2 date.

**Data model.** `images.timeseries: true` makes every id
`<location>@<date>`. Paths may use `{location}` and `{date}` as well as
`{id}`; a source without `{id}` or `{date}` (the annual embedding,
`images/ae/{location}.tif`) is shared by all dates of a location, and the
image cache is keyed on the file, so it is read once rather than once a
date. `Project.siblings(id)` gives the dates of a location, the order a
user sees shuffles locations but keeps the dates of one together, and
next/previous go to the next or previous location.

**Labelling page.** All masks of the location are loaded when it is
opened, each in its own `MaskDocument` with its own undo history
(`src/stores/segmentation/timeSlice.ts`); going to another date swaps
which document the page edits, so it takes no request. Alt and the wheel,
PgUp/PgDn, the timeline under the views, or Home/End change the date. A
brush stroke held down whilst scrolling is carried onto every date it
reaches; on release it is painted on every date from the one it started on
to the one on screen. Scrolling back towards the start retracts the sweep
as it goes, putting each date it leaves back as it was before the stroke
(including whether it had unsaved changes), so an overshoot can be undone
before releasing (`src/segmentation/map/painter.ts`). Save saves every date with changes.

**Speed.** Views are fetched, decoded into ImageBitmaps and kept in the
browser, nearest dates first (`src/segmentation/map/viewCache.ts`), and
each map draws them onto one canvas rather than rebuilding its image
source. Measured under xvfb with software WebGL, one step takes about 60 ms
with one view and 115 ms with three, almost all of it in WebGL; with a GPU
it should be much less, which has not been checked yet. Colouring a
1024 × 1024 mask went from 49 ms to 23 ms with a lookup table.

**Pixel series panel** (Y, or the button on the timeline). It follows the
pixel under the mouse and can be pinned. It shows reflectance of B2, B3,
B4, B8 and B11, NDVI and NDSI over the dates when the per-date source has
12 or 13 bands (assumed to be Sentinel-2 in band order), the class on each
date at that pixel, and the 64 embedding values. The first pixel of a
location takes 0.3 s on the server, as every band of every date is loaded
into the image cache; later pixels take about 2 ms.

**AI.** In a time-series project the AI button calls
`POST /images/<id>/predict-series`: one model is trained on the pixels
painted on any date, each with that date's bands plus the embedding, and
every date is predicted on its own. Test pixels are held back per class
over all dates, so the score mixes dates.

**Test project.** `/home/ali/projects/iris/ts-landcover`, built by
`scripts/demo_data/ts_01_build.py` and `ts_02_write_config.py`: three
locations near Moscow (tiles 37UCB, 37UDB, 37VCC) with 10, 14 and 15
Sentinel-2 dates of 2019 or 2020 and the AlphaEarth chip of the same year,
port 5070, classes that change through the year (crop, bare field, snow,
cloud, shadow). `cypress/e2e/timeseries.cy.js` runs against a copy of it
with `CYPRESS_TIMESERIES=1`.

**Not done, and known limitations.**
Undo works per date: undoing a sweep means undoing on each date it
painted. Memory grows with dates: each date keeps up to 15 undo steps of
two full masks, and three views of 15 dates at 1024 × 1024 are 180 MB of
decoded images. Nothing ties the labels of a pixel together over time, so
"propagate until the next change" or a change log would be new work, as
would a model that uses neighbouring dates as features. The NDVI and NDSI
in the panel assume Sentinel-2 band order rather than reading it from the
config. The image list in the top bar lists every date of every location.
