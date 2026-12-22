"""Shared test setup. All test files are written to tests/_work (never to a temp directory)."""
import os
import shutil
from pathlib import Path

import pytest

WORK_ROOT = Path(__file__).resolve().parent / "_work"

# Must be set before python.messenger is imported for the first time
os.environ["MESSENGER_DIR"] = str(WORK_ROOT / "api")
os.environ.setdefault("SECRET_KEY", "test-secret-key")


@pytest.fixture
def work_dir(request: pytest.FixtureRequest) -> Path:
    """An empty folder below tests/_work that belongs to the current test."""
    path = WORK_ROOT / "storage" / request.node.name.replace("[", "_").replace("]", "")
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path
