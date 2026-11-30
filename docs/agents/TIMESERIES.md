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
