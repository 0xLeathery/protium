import os,sys,zlib,re,struct,time
root=os.path.expanduser('~/.cache/mesa_shader_cache'); out=sys.argv[1]; since=time.mktime((2026,12,13,13,31,0,0,0,-1))
n=0;seen=set()
for d in os.listdir(root):
  dp=os.path.join(root,d)
  if not os.path.isdir(dp): continue
  for f in os.listdir(dp):
    p=os.path.join(dp,f)
    if os.path.getmtime(p)<since: continue
    b=open(p,'rb').read(); i=b.find(b'\x78\xda',0,300)
    if i<0: continue
    try: data=zlib.decompress(b[i:])
    except Exception: continue
    if b'metal_stdlib' not in data: continue
    for m in re.finditer(rb'[A-Za-z_][A-Za-z0-9_]*\x00',data):
      e=m.end()-m.start(); x=m.start()
      if x<8: continue
      el,cl=struct.unpack_from('<II',data,x-8)
      if el!=e or cl<50 or m.end()+cl>len(data): continue
      code=data[m.end():m.end()+cl-1]
      if b'metal_stdlib' not in code[:2000]: continue
      if code in seen: continue
      seen.add(code); n+=1
      kind='frag' if b'fragment ' in code and re.search(rb'\nfragment ',code) else ('vert' if re.search(rb'\nvertex ',code) else 'kern')
      open(os.path.join(out,f'{n:05d}.{kind}.metal'),'wb').write(code)
print(n)
