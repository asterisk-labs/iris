# IRIS - Intelligently Reinforced Image Segmentation<sup>1</sup>
<sup>1</sup>Yes, it is a <a href="https://en.wikipedia.org/wiki/Backronym">backronym</a>.


[![GitHub Actions](https://img.shields.io/github/actions/workflow/status/gt-sse-center/iris/ci.yml?logo=githubA)](https://github.com/gt-sse-center/iris/actions?query=workflow%3ACI)
[![codecov](https://codecov.io/gh/loriab/iris/graph/badge.svg)](https://codecov.io/gh/loriab/iris)
[![Docs Config](https://img.shields.io/badge/Docs-configuration_file-lightblue)](https://github.com/gt-sse-center/iris/blob/master/docs/config.md)
![python](https://img.shields.io/badge/python-3.12+-blue.svg)
![License](https://img.shields.io/github/license/gt-sse-center/iris)
<!--[![Documentation
Status](https://img.shields.io/github/actions/workflow/status/MolSSI/QCManyBody/ci.yml?label=docs&logo=readthedocs&logoColor=white)](https://molssi.github.io/QCManyBody/)-->
<!--[![Conda (channel
only)](https://img.shields.io/conda/vn/conda-forge/qcmanybody?color=blue&logo=anaconda&logoColor=white)](https://anaconda.org/conda-forge/qcmanybody)-->


<img src="preview/segmentation.png" />

Tool for manual image segmentation of satellite imagery (or images in general). It was designed to accelerate the creation of machine learning training datasets for Earth Observation. This application is a flask app which can be run locally. Special highlights:
* Support by AI when doing image segmentation: LightGBM or a linear model (for embeddings), chosen in Preferences
* Multiple and configurable views for multispectral imagery
* Simple setup with pip and one configuration file
* Platform independent app (runs on Linux, Windows and Mac OS)
* Multi-user support: work in a team on your dataset and merge the results

## Installation

### Prerequisites

IRIS requires Python 3.12 or higher. Node.js 20 (see `.nvmrc`) is only needed to rebuild the frontend, whose built bundle is committed. We recommend using [UV](https://docs.astral.sh/uv/) for Python and dependency management.

#### Install UV

**macOS and Linux:**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows:**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**Alternative (using pip):**
```bash
pip install uv
```

#### Install Node.js

Only needed if you change the frontend (`src/`): Node.js 20, as in `.nvmrc`.

**Using Node Version Manager (recommended):**
```bash
# Install nvm (macOS/Linux)
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.0/install.sh | bash

# Install and use the Node.js version in .nvmrc (20)
nvm install
nvm use
```

**Direct installation:**
- Download from [nodejs.org](https://nodejs.org/)
- Or use your system package manager (brew, apt, etc.)

### Install IRIS

#### Quick Installation (Recommended)

1. **Clone the repository:**
```bash
# true upstream
# git clone git@github.com:ESA-PhiLab/iris.git
# pseudo-upstream for GT CSSE collaboration
git clone https://github.com/gt-sse-center/iris
cd iris
```

2. **Run the installation script:**
```bash
# This script will install UV (if needed) and set up IRIS
./install.sh
```

3. **Frontend:** nothing to do. The built bundle (`iris/static/dist`) is
   committed, so a checkout runs without Node. You only need `npm install &&
   npm run build` if you change the frontend source (see
   [Frontend Development](#frontend-development)).

#### Manual Installation

1. **Clone the repository:**
```bash
git clone https://github.com/gt-sse-center/iris
cd iris
```

2. **Install IRIS using UV:**
```bash
# This will automatically create a virtual environment and install all dependencies
uv sync
```

3. **Frontend:** nothing to do. The built bundle (`iris/static/dist`) is
   committed, so a checkout runs without Node. You only need `npm install &&
   npm run build` if you change the frontend source (see
   [Frontend Development](#frontend-development)).

4. **Run commands with UV (recommended):**
```bash
# UV automatically manages the environment - use 'uv run' for commands
uv run iris demo

# Or activate the environment manually if preferred
source .venv/bin/activate  # On macOS/Linux
# or
.venv\Scripts\activate     # On Windows
```

### Verify Installation

After installation, you can verify everything is working correctly:

```bash
# Run the installation test
uv run python environment_scripts/verify_installation.py

# Verify frontend build
ls iris/static/dist/adminApp.js  # Should exist

# Run the test suite
uv run pytest iris/tests/

# Or try the demo directly
uv run iris demo
```


## Usage

Once installed, you can run the demo version of IRIS

```bash
uv run iris demo
```

If you run IRIS from within a test runner (for example when running pytest) or other tooling that passes its own CLI flags, you can separate IRIS-specific arguments using `--`. Everything after `--` will be treated as IRIS arguments. Example:

```
pytest -v ... -- demo
```

Having run the demo, you can then create a personalised config file, based on _demo/cloud-segmentation.json_. With your own config file, you can then instantiate your own custom project. <a href="https://github.com/ESA-PhiLab/iris/blob/master/docs/config.md">Here is a guide</a> on how to write your own config file.

The images must be georeferenced GeoTIFFs, ideally COGs: each view is a map that shows the image at its place, over satellite imagery.

```bash
uv run iris label <your-config-file>
```

A project on the Hugging Face Hub is downloaded to a folder of the same name in the current directory and opened from there. The masks are saved in that folder too.

```bash
uv run iris label hf://datasets/asterisk-labs/iris-datasets/hyperspectral/project.json
```

### Project Management Commands

IRIS provides convenient commands for creating and managing projects:

```bash
# launch a project (or create it if it doesn't exist yet)
uv run iris launch <project-name>

# Remove a project (with confirmation prompt)
uv run iris rm <project-name>

# Export every annotated image as a GeoTIFF with its merged mask
# (to ./exports by default; -o picks another folder)
uv run iris export-all <your-config-file>
uv run iris export-all demo -o /path/to/exports
```

The `launch` command will:
- Create a new project from the demo template if the folder doesn't exist
- Launch an existing project by finding `cloud-segmentation.json` or any `.json` config file
- Provide clear error messages if no suitable config is found

The `rm` command safely removes project folders with confirmation and prevents accidental deletion of the demo folder.

It is recommended to use a keyboard and mouse with scrollwheel for IRIS. Currently, control via trackpad is limited and awkward.

### Admin Interface

IRIS includes a modern React-based admin interface for managing users, viewing progress, and monitoring annotation quality:

```bash
# Access the admin interface at http://localhost:5000/admin
# First user becomes admin automatically
```

**Admin Features:**
- **User Management**: View all users, manage admin privileges, track annotation progress
- **Image Progress**: Monitor which images have been annotated and by whom  
- **Quality Metrics**: View annotation scores and difficulty ratings (time spent is not recorded yet)
- **Modern UI**: React Single Page Application with fast navigation

Each user is given a random `image_seed` when their account is created,
which sets the order they see images in. Before November 2026 every user
created by one server process got the same seed (the default was drawn
once at import), so users on an older project may share an order. Existing
databases keep their seeds; to spread users out, set `image_seed` on the
`user` table to distinct values with any SQLite client. Users will see a
different ordering afterwards.

### Docker

You can also use Docker to deploy IRIS. The Docker image uses the modern pyproject.toml configuration for reliable dependency management.

```bash
# Build the image
docker build --tag iris .

# Run with port forwarding and volume mount
docker run -p 5000:5000 -v <dataset_path>:/dataset/ --rm -it iris label /dataset/cloud-segmentation.json
```

Two things in the project config matter inside a container: `"port"`
defaults to 5000 (change the `-p` mapping if you set another), and `"host"`
defaults to `127.0.0.1`, which is not reachable from outside the container, so
set `"host": "0.0.0.0"` in the config you mount. The project directory needs to
be given as a volume to docker.

### Run on Github Codespaces
To run in a [Github codespace](https://docs.github.com/en/codespaces/overview) fork this repository, then in the Github UI select `Code/Codespaces/Open in codespace`. Run `pip install -e .` and then `iris demo`. You will see a popup that there is an app on port 5000, click the link to open a new window showing Iris!


## Development and Testing

### Frontend Development

IRIS includes a modern React/TypeScript admin interface. The built bundle in
`iris/static/dist` is committed, so a plain checkout works without Node. If
you change anything under `src/`, rebuild and commit the bundle with your
change; CI rebuilds it and fails if the committed copy is stale.

```bash
# Use the Node version in .nvmrc (currently 20): `nvm use`
# Install dependencies
npm install

# Build for production, then commit iris/static/dist along with your change
npm run build

# Development with hot reload (optional)
npm run dev  # Runs Vite dev server on port 3000
```

Do not hand-merge conflicts in `iris/static/dist`; take either side, run
`npm run build`, and commit the result.

The admin interface features:
- **Modern React SPA** with client-side routing
- **TypeScript** for type safety and better development experience  
- Flask serves the JSON API (`/api/v1`, listed in `iris/api/__init__.py`) and thin page templates; the pages themselves are React

### Running Tests

IRIS includes a comprehensive test suite using pytest. The tests are located in `iris/tests/` and include fixtures for Flask app testing and project state management.

```bash
# Run the Python test suite
uv run pytest iris/tests/

# Run tests with verbose output
uv run pytest iris/tests/ -v

# Run specific test file
uv run pytest iris/tests/test_models_user.py -v

# Frontend-specific checks
npx tsc --noEmit  # TypeScript type checking
```

The test suite includes:
- CLI argument parsing tests
- User model and authentication tests  
- Project configuration and utility tests
- Image processing and band expression validation
- Deep dictionary merging utilities
- Frontend build and type checking (in CI)

### E2E Testing with Cypress

IRIS includes end-to-end tests for the React-based UI using Cypress. These tests verify user workflows like opening the preferences modal, editing settings, and saving configurations.

```bash
# Run Cypress tests in headless mode (requires IRIS server running)
npm run cypress:headless

# Open Cypress interactive test runner
npm run cypress

```

**Note:** Cypress tests require the IRIS server to be running. Start it with `uv run iris demo` in a separate terminal before running tests.

**Visit the official iris Github page:  https://github.com/ESA-PhiLab/iris**
