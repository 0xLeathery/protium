"""Fails when Metal source declares a register inside a loop and reads it there before setting it.

    msl_loop_check.py <file with the source, e.g. the stderr of a run with MESA_KK_DEBUG=msl>
"""
import re,sys
src=open(sys.argv[1],errors='replace').read()
bad=[]
lines=src.split('\n')
stack=[]  # (is_loop, declared set, assigned set)
for ln in lines:
    s=ln.strip()
    opens=ln.count('{'); closes=ln.count('}')
    for _ in range(closes):
        if stack: stack.pop()
    m=re.match(r'^(?:uint|int|float|bool|ulong|half|ushort)\d* (r\d+);$',s)
    if m and stack:
        stack[-1][1].add(m.group(1))
    else:
        am=re.match(r'^(r\d+) = (.*)$',s)
        rhs=am.group(2) if am else s
        for r in re.findall(r'\br\d+\b',rhs):
            # find the frame that declared r
            for fr in reversed(stack):
                if r in fr[1]:
                    if fr[0] and r not in fr[2] and fr not in [b[1] for b in bad]:
                        bad.append((r,fr))
                    break
        if am:
            for fr in reversed(stack):
                if am.group(1) in fr[1]:
                    fr[2].add(am.group(1)); break
    for _ in range(opens):
        stack.append([s.startswith('while') or s.startswith('for') or s=='do {', set(), set()])
names=sorted({b[0] for b in bad})
print(f"msl loop check: {len(names)} register(s) declared in a loop and read there before set: {' '.join(names) or '-'}")
sys.exit(1 if names else 0)
