import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.disable(logging.WARNING)

from app import faults  # noqa: E402
from app.engine import Engine  # noqa: E402


@pytest.fixture
def engine():
    faults.clear()
    e = Engine(":memory:")
    e.bootstrap()
    yield e
    faults.clear()
