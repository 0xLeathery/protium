#!/usr/bin/env python3
"""Compare the Metal source KosmicKrisp printed (KK_DEBUG=msl) in two logs.

   msl_blocks.py <first.log> <second.log>

Each shader's source is taken from "#include <metal_stdlib>" to the next line that starts with
"MESA:" or the end, with "MESA: info: " prefixes removed. Says how many of the second log's
shaders appear byte for byte in the first, and shows the first difference of one that does not.
Exit 0 when all do.
"""
import difflib
import hashlib
import sys


def blocks(path):
    out, cur = [], None
    with open(path, errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("MESA: info: "):
                body = line[len("MESA: info: "):]
                if cur is not None:
                    out.append("\n".join(cur))
                    cur = None
                if "metal_stdlib" in body:
                    cur = [body]
                continue
            if line.startswith("MESA:"):
                if cur is not None:
                    out.append("\n".join(cur))
                    cur = None
                continue
            if "#include <metal_stdlib>" in line and cur is None:
                cur = [line]
            elif cur is not None:
                cur.append(line)
    if cur is not None:
        out.append("\n".join(cur))
    return [b.rstrip() for b in out if b.strip()]


def main():
    a, b = blocks(sys.argv[1]), blocks(sys.argv[2])
    seen = {hashlib.sha1(x.encode()).hexdigest() for x in a}
    missing = [x for x in b if hashlib.sha1(x.encode()).hexdigest() not in seen]
    print(f"first: {len(a)} shaders; second: {len(b)}, of which {len(b) - len(missing)} are in the first byte for byte")
    if missing and a:
        # the nearest shader of the first log, to show what differs
        x = missing[0]
        near = max(a, key=lambda y: difflib.SequenceMatcher(None, x[:4000], y[:4000]).quick_ratio())
        diff = list(difflib.unified_diff(near.splitlines(), x.splitlines(), "first", "second", n=1, lineterm=""))
        print("\n".join(diff[:40]))
    return 0 if b and not missing else 1


sys.exit(main())
