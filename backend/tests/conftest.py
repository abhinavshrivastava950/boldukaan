import sys
from pathlib import Path

# Let `pytest` work from the repo root as well as from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


import pytest


@pytest.fixture
def frozen_clock(monkeypatch):
    """Pin the shop clock (app.db.now and every module that imported it) to one moment."""
    from app import db as db_module
    original = db_module.now
    moment = original()
    for name, module in list(sys.modules.items()):
        if (name == "app" or name.startswith("app.")) and getattr(module, "now", None) is original:
            monkeypatch.setattr(module, "now", lambda: moment)
    return moment


@pytest.fixture
def set_app_shop(monkeypatch):
    """Point the FastAPI app at a test shop for one test.

    Starlette keeps app.state entries in State._state, not in the instance __dict__,
    so monkeypatch.setattr (pytest 9.2+) deletes them on undo. Patch the dict instead.
    """
    from app.main import app

    def use(shop):
        monkeypatch.setitem(app.state._state, "shop", shop)
    return use
