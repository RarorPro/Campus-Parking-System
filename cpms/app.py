"""Application factory: configuration, container and views."""
import json
import os
import secrets
import sys
from pathlib import Path

from flask import Flask

from .container import Container
from .seed import seed_demo_data
from .services.evidence import EvidenceStore
from .views import register_views

if getattr(sys, "frozen", False):  # CPMS.exe keeps its data in a folder next to itself
    INSTANCE_FOLDER = Path(sys.executable).resolve().parent / "CPMS data"
else:
    INSTANCE_FOLDER = Path(__file__).resolve().parent.parent / "instance"


def create_app(config: dict | None = None, container: Container | None = None) -> Flask:
    """Build the web application. Tests pass their own configuration and container."""
    app = Flask("cpms.views")
    app.config.update(
        DATABASE=INSTANCE_FOLDER / "cpms.sqlite3",
        UPLOAD_FOLDER=INSTANCE_FOLDER / "evidence",
        DEMO_MODE=os.environ.get("CPMS_DEMO", "1") == "1",
        PUBLIC_URL=os.environ.get("CPMS_PUBLIC_URL", "http://127.0.0.1:5000"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        # Turn on when the application is served over HTTPS (NFR2).
        SESSION_COOKIE_SECURE=os.environ.get("CPMS_HTTPS", "0") == "1",
    )
    app.config.update(config or {})
    if "SECRET_KEY" not in (config or {}):
        app.config.update(_load_or_create_secrets(INSTANCE_FOLDER / "secrets.json"))

    if container is None:
        container = Container(
            app.config["DATABASE"],
            is_demo=app.config["DEMO_MODE"],
            build_pass_link=lambda code: f"{app.config['PUBLIC_URL']}/pass/{code}",
        )
        if app.config["DEMO_MODE"]:
            seed_demo_data(container)

    app.extensions["cpms"] = container
    app.extensions["evidence"] = EvidenceStore(Path(app.config["UPLOAD_FOLDER"]))
    register_views(app)
    return app


def _load_or_create_secrets(path: Path) -> dict[str, str]:
    """Random keys, created at the first start and kept outside version control."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        keys = {name: secrets.token_urlsafe(32) for name in ("SECRET_KEY", "GATE_API_KEY")}
        path.write_text(json.dumps(keys, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))
