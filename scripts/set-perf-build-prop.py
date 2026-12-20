#!/usr/bin/env python3
"""Set only the timeout experiment property, preserving the existing file inode."""
import os
import re
import sys

with open(sys.argv[1], 'r+b') as prop_file:
    data = prop_file.read()
    key = rb'^[ \t]*ro\.hw_timeout_multiplier[ \t]*=[^\r\n]*'
    old = re.findall(key, data, re.MULTILINE)
    if len(old) > 1:
        sys.exit('multiple existing timeout multiplier definitions')
    new = b'ro.hw_timeout_multiplier=4'
    if old:
        data = re.sub(key, new, data, flags=re.MULTILINE)
    else:
        data = data.rstrip(b'\r\n') + b'\n' + new + b'\n'
    prop_file.seek(0)
    prop_file.write(data)
    prop_file.truncate()
    prop_file.flush()
    os.fsync(prop_file.fileno())
