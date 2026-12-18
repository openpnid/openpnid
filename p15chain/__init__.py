"""p15chain — the old name of OpenPnID (up to 0.11.13). Kept as an alias for two versions (0.12.x):
`python3 -m p15chain …` runs `openpnid …`, and `import p15chain.db` gives the module `openpnid.db` (the same object).
New code and scripts: use `openpnid`."""

import importlib
import importlib.abc
import importlib.util
import sys

import openpnid as _openpnid


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        if name.startswith("p15chain.") and name != "p15chain.__main__":
            return importlib.util.spec_from_loader(name, self)
        return None

    def create_module(self, spec):
        return importlib.import_module("openpnid" + spec.name[len("p15chain"):])

    def exec_module(self, module):
        pass


if not any(isinstance(f, _Alias) for f in sys.meta_path):
    sys.meta_path.insert(0, _Alias())

# a package without modules of its own (only __main__.py): every submodule comes from openpnid through _Alias
__version__ = getattr(_openpnid, "__version__", "")
