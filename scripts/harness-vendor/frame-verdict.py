#!/usr/bin/env python3
"""Print page|dialog|no-page for a PNG, using the shared checker so the lane and the suite agree."""
import importlib.util, pathlib, sys
here = pathlib.Path(__file__).resolve()
for c in (here.parent / "check-frame.py",
          here.parents[1] / "check-frame.py",
          here.parents[2] / "tests" / "check-frame.py",
          here.parents[2] / "scripts" / "check-frame.py"):
    if c.exists():
        spec = importlib.util.spec_from_file_location("check_frame", c)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        code, _reason, _lines = mod.verdict(pathlib.Path(sys.argv[1]))
        print({0: "page", 1: "dialog", 2: "no-page"}.get(code, "unknown"))
        sys.exit(0)
print("unknown")
