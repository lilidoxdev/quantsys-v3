import re,io,sys,zipfile,time,requests,pandas as pd,urllib.parse as U
from concurrent.futures import ThreadPoolExecutor as T
from pathlib import Path
D=Path(sys.argv[1]);S=requests.Session();S.mount('https://',requests.adapters.HTTPAdapter(pool_maxsize=80,max_retries=5))
B='https://s3-ap-northeast-1.amazonaws.com/data.binance.vision';C='https://data.binance.vision/'
def ls(p,what):
    out=[];m=''
    while 1:
        x=S.get(f'{B}?delimiter=/&prefix={U.quote(p)}&marker={U.quote(m)}',timeout=60).text
        k=re.findall(r'<Key>(.*?)</Key>',x) if what=='k' else re.findall(r'<CommonPrefixes><Prefix>(.*?)</Prefix>',x)
        out+=k
        if '<IsTruncated>true' not in x or not k:return out
        m=re.search(r'<NextMarker>(.*?)</NextMarker>',x);m=m.group(1) if m else k[-1]
def get(k):
    for i in range(5):
        try:
            r=S.get(C+U.quote(k),timeout=60);r.raise_for_status()
            z=zipfile.ZipFile(io.BytesIO(r.content));t=z.read(z.namelist()[0]).decode();break
        except Exception as e:
            err=e;time.sleep(1+i)
    else:print('FAIL',k,err,flush=True);return []
    return [l.split(',') for l in t.splitlines() if l and l[0].isdigit()]
ex=T(64)
base='data/futures/um/monthly/klines/'
syms=[s.split('/')[-2] for s in ls(base,'p')]
syms=[s for s in syms if s.endswith('USDT')];print(len(syms),'symbols',flush=True)
for kind in ('k','f'):
    pre=(lambda s:f'{base}{s}/4h/') if kind=='k' else (lambda s:f'data/futures/um/monthly/fundingRate/{s}/')
    ks=[(s,k) for s,l in zip(syms,ex.map(lambda s:ls(pre(s),'k'),syms)) for k in l if k.endswith('.zip') and k[-11:-7]>='2020']
    if kind=='k':
        dk=[(s,k) for s,l in zip(syms,ex.map(lambda s:ls(f'data/futures/um/daily/klines/{s}/4h/{s}-4h-2026-12','k') ,syms)) for k in l if k.endswith('.zip')]
        ks+=dk
    print(kind,len(ks),'files',flush=True)
    rows=[]
    for (s,k),r in zip(ks,ex.map(lambda q:get(q[1]),ks)):
        rows+=[(s,int(x[0]),*[float(x[i]) for i in (1,2,3,4,7)]) for x in r] if kind=='k' else [(s,int(x[0]),float(x[2])) for x in r]
    df=pd.DataFrame(rows,columns=['s','t','o','h','l','c','qv'] if kind=='k' else ['s','t','fr'])
    df['t']=pd.to_datetime(df.t,unit='ms');df.drop_duplicates(['s','t']).to_parquet(D/f'{kind}.parquet');print(kind,len(df),df.t.min(),df.t.max(),flush=True)
