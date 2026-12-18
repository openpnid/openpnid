"""0.14.0: this module moved to openpnid/ops/connections.py — the operations are no longer part of the dashboard. The old name still
works: it is the same module."""
import sys

from ..ops import connections as _moved

sys.modules[__name__] = _moved
