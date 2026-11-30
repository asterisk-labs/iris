import json
import os
import shutil
from getpass import getpass
from os.path import join
from pathlib import Path
from typing import Union

import flask

__version__ = "1.0.0"

from iris.extensions import compress, db
from iris.project import Project
from iris.secret_key import load_secret_key


def get_demo_dir() -> Path:
    """Locate the demo project folder.

    Looked up, in order: `demo/` in the current directory, `demo/` next to
    the package (a checkout of the repository), and `iris/demo/` inside
    the package (when shipped as package data).
    """
    candidates = [
        Path.cwd() / "demo",
        Path(__file__).resolve().parent.parent / "demo",
        Path(__file__).resolve().parent / "demo",
    ]
    for candidate in candidates:
        if (candidate / "cloud-segmentation.json").exists():
            return candidate
    raise FileNotFoundError(
        "No demo project found. Run from a checkout of the IRIS repository, "
        "or use `iris label <your-config.json>` with your own project."
    )


def get_demo_file(example=None):
    return str(get_demo_dir() / "cloud-segmentation.json")

def find_config_file(folder_path: Union[str, Path]) -> Union[Path, None]:
    """Find a suitable config file in the given folder.

    Args:
        folder_path: Path to the folder to search in

    Returns:
        Absolute path to config file as Path object, or None if not found.
        Prefers 'cloud-segmentation.json', falls back to any .json file.
    """
    folder = Path(folder_path)

    # First try cloud-segmentation.json
    cloud_seg_path = folder / "cloud-segmentation.json"
    if cloud_seg_path.exists():
        return cloud_seg_path.resolve()

    # If not found, look for any .json file that might be a config
    json_files = list(folder.glob("*.json"))
    if json_files:
        return json_files[0].resolve()

    return None

def handle_launch_command(folder_name: str) -> Path:
    """Handle the launch command - create project if needed and launch it.

    Args:
        folder_name: Name of the project folder to launch or create

    Returns:
        Absolute path to the config file as Path object

    Raises:
        ValueError: If folder_name is empty or None
        FileNotFoundError: If demo folder is missing when creating new project
        RuntimeError: If no suitable config file found or project creation fails
    """
    if not folder_name:
        raise ValueError("Launch command requires a folder name!")

    folder_path = Path.cwd() / folder_name

    if folder_path.exists():
        # Folder exists, find config file
        config_file = find_config_file(folder_path)
        if not config_file:
            raise RuntimeError(
            f"No suitable config file found in '{folder_name}'. "
            "Expected 'cloud-segmentation.json' or another .json config file."
        )
        print(f"Launching existing project '{folder_name}' with config: {config_file.name}")
        return config_file
    else:
        # Folder doesn't exist, create it from demo
        try:
            demo_path = get_demo_dir()
        except FileNotFoundError as error:
            raise FileNotFoundError("Demo folder not found! Cannot create new project.") from error

        print(f"Creating new project '{folder_name}' from demo...")
        shutil.copytree(demo_path, folder_path, ignore=shutil.ignore_patterns("cloud-segmentation.iris"))

        config_file_from_demo = folder_path / "cloud-segmentation.json"
        config_file = folder_path / f"{folder_name}.json"
        config_file_from_demo.replace(config_file)
        if config_file_from_demo.exists():
            raise RuntimeError(f"Failed to create project: {config_file_from_demo} not replaced.")
        if not config_file.exists():
            raise RuntimeError(f"Failed to create project: {config_file} not found in copied demo.")

        try:
            dconfig = json.loads(config_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as err:
            raise RuntimeError(f"Error: Invalid JSON in {config_file}") from err
        dconfig["name"] = folder_name
        with config_file.open("w", encoding="utf-8") as fp:
            json.dump(dconfig, fp, indent=4)

        print(f"Project '{folder_name}' created successfully!")
        return config_file.resolve()


def handle_rm_command(folder_name: str, force: bool = False) -> None:
    """Handle the rm command - remove project folder with confirmation.

    Args:
        folder_name: Name of the project folder to remove
        force: Skip confirmation prompt if True

    Raises:
        ValueError: If folder_name is empty, None, or is 'demo'
        FileNotFoundError: If folder doesn't exist
    """
    if not folder_name:
        raise ValueError("Remove command requires a folder name!")

    if folder_name == "demo":
        raise ValueError("Cannot remove the demo folder!")

    folder_path = Path.cwd() / folder_name

    if not folder_path.exists():
        raise FileNotFoundError(f"Folder '{folder_name}' does not exist.")

    # Ask for confirmation unless force flag is set
    if not force:
        response = input(
            f"Are you sure you want to delete the project folder '{folder_name}'? "
            "This cannot be undone. (y/N): "
        )
        if response.lower() not in ['y', 'yes']:
            print("Deletion cancelled.")
            return

    shutil.rmtree(folder_path)
    print(f"Project folder '{folder_name}' has been deleted.")

# Legacy argparse function removed - now using Typer CLI in iris/cli.py


def start_server(
    project_file: str,
    debug: bool = False,
    production: bool = False,
    admin_user: str = None,
    admin_password: str = None,
):
    """
    Start the IRIS server with the given configuration.

    Args:
        project_file: Path to project configuration file
        debug: Enable debug mode
        production: Use production WSGI server (gevent)
        admin_user: Admin username for non-interactive creation
        admin_password: Admin password for non-interactive creation
    """
    # Create Flask app
    flask_app = create_app(project_file, {'debug': debug})

    # Register all blueprints
    register_extensions(flask_app)

    # Ensure database tables exist for this project's DB file before
    # attempting any queries (e.g. creating default admin). Previously
    # db.create_all() ran at module import time for the demo project only,
    # which caused a race when launching a newly copied project folder:
    # the DB file for the new project didn't exist and queries failed.
    with flask_app.app_context():
        db.create_all()
        db.session.commit()

    # Ensure default admin exists
    create_default_admin(flask_app, admin_user, admin_password)

    # Start server
    project = flask_app.extensions['iris']
    if production:
        import gevent.pywsgi
        app_server = gevent.pywsgi.WSGIServer((project['host'], project['port']), flask_app)
        print(f'IRIS is being served in production mode at http://{project["host"]}:{project["port"]}')
        app_server.serve_forever()
    else:
        flask_app.run(debug=project.debug, host=project['host'], port=project['port'])


def run_app():
    """
    Legacy entry point for backward compatibility.
    Now delegates to the modern Typer CLI.
    """
    from iris.cli import main
    main()


# Legacy CLI parsing removed - now using Typer

def create_app(project_file, args=None, db_uri=None):
    """Create the Flask app for a project file.

    Loads the project into a new `Project`, kept in `app.extensions['iris']`
    and reached through `iris.project.current_project()`, and configures the
    database (by default `iris.db` inside the project folder; `db_uri`
    overrides it, which tests use). Blueprints are added separately by
    `register_extensions`; `build_app` does both.
    """
    project = Project()
    project.load_from(project_file)
    project.debug = bool(args.get('debug', False)) if args else False

    # Create the flask app:
    app = flask.Flask(__name__)
    app.extensions['iris'] = project

    app.config.from_pyfile('config.py')
    app.config['SQLALCHEMY_DATABASE_URI'] = \
        db_uri or 'sqlite:///' + join(project['path'], 'iris.db')

    # An app with its own database (tests) must not write to the project folder
    app.config['SECRET_KEY'] = \
        os.urandom(32) if db_uri else load_secret_key(project['path'])

    # Register the extensions:
    db.init_app(app)
    compress.init_app(app)

    return app


def build_app(project_file, args=None, db_uri=None):
    """Create a fully registered app with its database tables in place."""
    app = create_app(project_file, args, db_uri=db_uri)
    register_extensions(app)
    with app.app_context():
        db.create_all()
        db.session.commit()
    return app

def create_default_admin(app, admin_user=None, admin_password=None):
    # Add a default admin account, unless the project has one already:
    name = admin_user if admin_user and admin_password else 'admin'
    with app.app_context():
        if User.query.filter_by(admin=True).first() is not None:
            return
        if User.query.filter_by(name=name).first() is not None:
            print(f'Warning: there is no admin, and the user "{name}" exists but is not one. '
                  'Start IRIS with --admin-user <new name> --admin-password <password> to create an admin.')
            return

    # Non-interactive mode (for CI/testing)
    if admin_user and admin_password:
        print(f'Creating admin user "{admin_user}" non-interactively...')
        admin = User(
            name=admin_user,
            admin=True,
        )
        admin.set_password(admin_password)
        with app.app_context():
            db.session.add(admin)
            db.session.commit()
        print(f'✅ Admin user "{admin_user}" created successfully')
        return

    # Interactive mode (original behavior)
    print('Welcome to IRIS! No admin user was detected so please enter a new admin password.')
    password_again = None
    password_valid = False
    while not password_valid:
        password = getpass('New admin password: ')
        if password=='' or ' ' in password:
            print('Password cannot be blank, and must not contain a space.')
        else:
            password_valid = True

    while password != password_again:
        password_again = getpass('Retype admin password: ')

    admin = User(
        name='admin',
        admin=True,
    )
    admin.set_password(password)
    with app.app_context():
        db.session.add(admin)
        db.session.commit()

def register_extensions(app):

    from iris.main import main_app
    app.register_blueprint(main_app)
    from iris.segmentation import register_segmentation_blueprints
    register_segmentation_blueprints(app)
    from iris.admin import register_admin_blueprints
    register_admin_blueprints(app)
    from iris.user import user_app
    app.register_blueprint(user_app, url_prefix="/user")

    from iris.api import register_api
    register_api(app)

# Importing the package has no side effects: no project is loaded and no
# app is created until `start_server` or `build_app` is called. The models
# are imported here so `iris.User` and `iris.Action` stay available.
from iris.models import Action, User  # noqa: E402, F401


if __name__ == '__main__':
    run_app()
