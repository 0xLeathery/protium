import re,sys
src=open(sys.argv[1]).read().split('\n')
# find main function body start: first line '{' after an entrypoint signature at depth 0
decl=re.compile(r'^    ([A-Za-z_][A-Za-z0-9_<>, ]*?) (t\d+);$')
tok=re.compile(r'\bt\d+\b')
# block path per line
path=[];paths=[];bid=0;stack=[]
for l in src:
    paths.append(tuple(stack))
    o=l.count('{'); c=l.count('}')
    for _ in range(c):
        if stack: stack.pop()
    for _ in range(o):
        bid+=1; stack.append(bid)
    # note: a line with both '} else {' handled: pop then push
decls={}; assign={}; uses={}
for i,l in enumerate(src):
    m=decl.match(l)
    if m: decls[m.group(2)]=(i,m.group(1)); continue
    s=l.strip()
    am=re.match(r'^(t\d+) = ',s)
    if am:
        assign.setdefault(am.group(1),[]).append(i)
        rest=s[len(am.group(0)):]
    else: rest=s
    for t in tok.findall(rest): uses.setdefault(t,[]).append(i)
out=list(src); n=0
for t,(di,ty) in decls.items():
    a=assign.get(t,[])
    if len(a)!=1: continue
    ai=a[0]; ap=paths[ai]
    ok=all(u>ai and paths[u][:len(ap)]==ap for u in uses.get(t,[]))
    if not ok: continue
    out[di]=None
    out[ai]=re.sub(r'^(\s*)(t\d+) = ',lambda m:f'{m.group(1)}{ty} {m.group(2)} = ',out[ai],1)
    n+=1
open(sys.argv[2],'w').write('\n'.join(x for x in out if x is not None))
print('inlined',n,'of',len(decls))
