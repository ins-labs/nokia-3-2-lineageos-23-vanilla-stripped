#!/usr/bin/env python3
"""Set experiment properties in a build.prop copy, preserving the file's inode.

Each argument is key=value. An existing definition of the same key is replaced in place; a key
that is not there is appended. Duplicate definitions of a key already in the file are refused,
because which one the property service would win is not something to guess at.
"""
import os
import re
import sys

if len(sys.argv) < 2:
    sys.exit('usage: set-perf-build-prop.py <build.prop> [key=value ...]')

path = sys.argv[1]
props = sys.argv[2:] or ['ro.hw_timeout_multiplier=4']

with open(path, 'r+b') as prop_file:
    data = prop_file.read()
    for prop in props:
        if '=' not in prop:
            sys.exit(f'not a key=value property: {prop}')
        key = prop.split('=', 1)[0].strip()
        pattern = rb'^[ \t]*' + re.escape(key.encode()) + rb'[ \t]*=[^\r\n]*'
        existing = re.findall(pattern, data, re.MULTILINE)
        if len(existing) > 1:
            sys.exit(f'multiple existing definitions of {key}')
        replacement = prop.encode()
        if existing:
            data = re.sub(pattern, lambda _m: replacement, data, flags=re.MULTILINE)
        else:
            data = data.rstrip(b'\r\n') + b'\n' + replacement + b'\n'
    prop_file.seek(0)
    prop_file.write(data)
    prop_file.truncate()
    prop_file.flush()
    os.fsync(prop_file.fileno())
