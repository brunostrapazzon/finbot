import os

import pytest

so_sqlite = pytest.mark.skipif(
    bool(os.environ.get("TEST_DATABASE_URL")),
    reason="comportamento específico do SQLite",
)
