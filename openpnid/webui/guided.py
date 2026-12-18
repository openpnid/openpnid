"""0.14.0: this module moved to openpnid/ops/guided.py — the operations are no longer part of the dashboard. The old name still
works: it is the same module."""
import sys

from ..ops import guided as _moved

sys.modules[__name__] = _moved
