#!/usr/bin/env python3
"""Exit non-zero unless every pass in the arguments is green."""
import json
import sys

bad = []
for path in sys.argv[1:]:
    data = json.load(open(path))
    variant = data.get("variant", path)
    if not data.get("passed"):
        bad.append("%s: failed tests %s" % (variant, data.get("failed")))
    elif data.get("partial"):
        bad.append("%s: partial tests %s" % (variant, data.get("partial")))
    print("%-10s passed=%s failed=%s partial=%s"
          % (variant, data.get("passed"), data.get("failed"), data.get("partial")))
if bad:
    print("\n".join(bad))
    sys.exit(1)
