# Demo and test projects from local data

One-off scripts that built the two test projects used in November 2026. They
read the Sentinel-2 archive under `/mnt/raid` and the AlphaEarth samples under
`/data/AE-samples` (both read-only), keep intermediate files in `work/` next
to them (git-ignored), and write the projects under
`/home/ali/projects/iris/`. Paths and choices are hard-coded; adapt rather
than reuse as they are.

**Land cover with embeddings** (`/home/ali/projects/iris/ae-landcover`): ten
1024 × 1024 cubes, each 13 Sentinel-2 L1C bands (reflectance × 10000) and 64
AlphaEarth bands (raw int8) of the same year, as tiled, band interleaved
GeoTIFFs.

1. `01_match_alphaearth_to_s2.py`: AlphaEarth chips that lie inside a local
   Sentinel-2 scene of the same year with under 10% cloud.
2. `02_pick_clear_scenes.py`: per chip, the clearest scene that covers all of
   it, and a contact sheet to choose from.
3. `03_build_landcover_cubes.py`: the cubes, thumbnails and metadata for the
   chosen chips (indices in `PICK`).
4. `04_write_landcover_configs.py`: project files for the instances.

Only chips whose shard is downloaded can be used, which left 34 chips, mostly
in western Russia. The project files were edited by hand afterwards (chat
turned off, the placeholder class dropped, PCA views and ports added), so the
JSON files in the project folder, not script 4, are the current versions.

**Clouds over Sentinel-2** (`/home/ali/projects/iris/s2-cloud-test`): ten
crops with 13 bands resampled to 10 m.

1. `s2_cloud_01_survey.py`: one scene per tile with 20 to 70% cloud.
2. `s2_cloud_02_shortlist.py`: the best 1024 px window of each, as a contact
   sheet.
3. `s2_cloud_03_build.py`: the images and the project file.

**Time series** (`/home/ali/projects/iris/ts-landcover`): three
locations, each with one AlphaEarth chip and 10 to 15 Sentinel-2 dates of
the same year, as separate files per date (`images/s2/<location>@<date>.tif`)
and one embedding per location (`images/ae/<location>.tif`).

1. `ts_01_build.py`: screens every scene of the chip's tile and year at
   160 m, keeps the clearest per 20-day bin, and writes the files and
   thumbnails. It needs pandas, as script 1 above does.
2. `ts_02_write_config.py`: the project file.

Run them pinned to a few cores (`taskset -c 48-63`) with
`GDAL_NUM_THREADS=1`. The first script needs pandas and pyarrow, which IRIS
does not install:
`uv run --no-project --python 3.12 --with pandas --with pyarrow --with rasterio python 01_match_alphaearth_to_s2.py`.
