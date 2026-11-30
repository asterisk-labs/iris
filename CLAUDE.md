# IRIS: notes for agents

IRIS is a labelling tool for satellite imagery: a Flask backend serving a
JSON API and server-rendered views, and a React frontend where users paint
masks and train a per-image model. This branch of development is the ESA
"IRIS Evolution towards Embeddings" project; the plan is
`docs/agents/IMPLEMENTATION_PLAN.md`.

Machine rules for cirrus (Slurm for GPUs, `/data` is read-only data, shared
cores and memory) are in `~/.claude/CLAUDE.md` and apply here.

## Repository and workflow

- Remotes: `upstream` is asterisk-labs/iris, where work happens. PRs go into
  `overhaul`, never `master`. `origin` is gt-sse-center/iris and `esa` is
  ESA-PhiLab/iris; read them, don't push to them.
- Ali merges PRs. Keep a PR as a draft while working: CI runs once, when a
  PR is marked ready for review (`.github/workflows/ci.yml`), not on pushes.
  Test locally; don't wait on CI.
- Fix bugs only in code your change rewrites anyway. Log the others in
  `docs/agents/bugs.md`.
- Prose (docs, commits, PR text) is British English, plain and specific:
  numbers rather than adjectives, failures stated as failures. The
  `ali-voice` skill describes the style. Ali is a Python developer, so
  explain frontend changes in Python terms.

## Layout

- `iris/api/__init__.py`: every API route, under `/api/v1`, and each needs a
  login unless marked public (`iris/tests/test_api_v1.py` checks this, and
  that every URL in `src/` exists). Config routes are in
  `iris/api/routes/config.py`.
- `iris/project.py`: one `Project` per app, reached with `current_project()`.
  Loads the config, finds images, reads bands (cached, `iris/imagecache.py`),
  renders views.
- `iris/schema.py`: the project config schema (Pydantic). After changing it,
  run `python -m iris.schema` to regenerate `src/types/config.generated.ts`,
  and update `docs/config.md`.
- `iris/expressions.py`: view expressions such as `pca($S2.B1:B13)`,
  evaluated without `eval`.
- `iris/ml/`: the per-image models and the train/test split;
  `iris/segmentation/training.py` builds the features.
- `iris/ordering.py`: the order in which a user sees images.
- `src/segmentation-app.tsx`: the labelling page. State is one Zustand store
  built from slices in `src/stores/segmentation/`. Each view is a MapLibre
  map (`src/components/segmentation/MapView.tsx`) over Esri imagery, so only
  georeferenced images are shown. The mask is
  `src/segmentation/mask/MaskDocument.ts`.
- `iris/static/dist/`: the built frontend, committed. Rebuild and commit it
  whenever `src/` changes; on a merge conflict, rebuild rather than merge it.

## Setting up and testing

```bash
uv sync --all-extras --dev                      # .venv, Python 3.12+
taskset -c 48-63 .venv/bin/python -m pytest -q  # about 500 tests, 1 min
export PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH
npm ci && npx tsc --noEmit && npx vitest run && npm run build
```

Cypress needs a running server. Copy the demo, set a free port in its JSON,
start it, and run the specs against it:

```bash
.venv/bin/iris label <copy>/cloud-segmentation.json --admin-user admin --admin-password 123
CYPRESS_BASE_URL=http://127.0.0.1:<port> xvfb-run -a npx cypress run
```

Things that went wrong before:

- Check a port is free (`ss -ltnp | grep :<port>`) before starting a server,
  and stop the servers you start. Note the PID you start rather than using
  `pkill` patterns.
- Never point a test at a project someone is using: saving preferences
  writes `<project>.iris/user_config/<id>.json`, which changes their results.
- Pin servers and benchmarks with `taskset`, and keep
  `segmentation.ai_model.n_jobs` small: on 192 cores LightGBM with all
  threads is about 500 times slower. Timings on this busy machine vary by up
  to 2×, so compare alternating runs, not single ones.
- Several IRIS servers on `localhost` share one login cookie. Open them
  under different host names (`localhost` and `127.0.0.1`) to stay logged
  into both.

## State on 2026-11-30

Merged into `overhaul`: #31 (model choice in Preferences, server-side split
and scores, PCA views) and #22 (security: SameSite cookie, a secret key kept
in `<project>.iris/secret_key`, POST-only logout). Not merged: the branch
`brightness-rerender` (the slider re-renders views on the server; no PR
yet). Next on the plan is the
time-series viewer, T1.2.3; the brief is `docs/agents/TIMESERIES.md`.
