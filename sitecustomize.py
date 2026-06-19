from __future__ import annotations

import os


# Keep pytest isolated from unrelated globally installed plugins so the MVP
# behaves consistently on local machines and in lightweight hackathon demos.
os.environ.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
