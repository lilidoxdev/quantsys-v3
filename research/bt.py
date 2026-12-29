import numpy as np,pandas as pd,sys
D=sys.argv[1]
k=pd.read_parquet(D+'/k.parquet');f=pd.read_parquet(D+'/f.parquet')
BAD=('USDC','BUSD','TUSD','USDP','FDUSD','DAI','UST','USTC','EUR','GBP','BTCDOM','DEFI','USD1','USDE','FOOTBALL','BLUEBIRD')
k=k[~k.s.str[:-4].isin(BAD)]
C4=k.pivot(index='t',columns='s',values='c').astype('float64');Q4=k.pivot(index='t',columns='s',values='qv')
# decision at 00:00 UTC of day d: uses bars opened before d. exec = close of the 00:00-04:00 bar (04:00 UTC): 4h delay
C=C4.groupby(C4.index.normalize()).last().ffill(limit=1);C.index+=pd.Timedelta('1D')      # close known at index
Q=Q4.groupby(Q4.index.normalize()).sum(min_count=6);Q.index+=pd.Timedelta('1D')
X=C4[C4.index.hour==0].copy()                                 # price at 04:00 of day d
idx=C.index.intersection(X.index);C,Q,X=C.loc[idx],Q.loc[idx],X.loc[idx]
last=C4.ffill();LX=last[last.index.hour==0].loc[idx]           # last price for delisted names
R=(LX.shift(-1)/LX-1)                                         # return held d 04:00 -> d+1 04:00
f['d']=(f.t-pd.Timedelta('4h')-pd.Timedelta('1s')).dt.normalize()
F=f.groupby(['d','s']).fr.sum().unstack().reindex(index=idx,columns=C.columns).fillna(0) # paid during holding day d
Fk=f.assign(d=(f.t-pd.Timedelta('1s')).dt.normalize()+pd.Timedelta('1D')).groupby(['d','s']).fr.sum().unstack().reindex(index=idx,columns=C.columns) # known at d
r=C.pct_change(fill_method=None);vol=r.rolling(30,min_periods=20).std()
age=C.notna().cumsum()
qv=Q.rolling(30,min_periods=20).median()
def universe(n=60,minq=5e6,minage=60):
    ok=(age>=minage)&(qv>minq)&C.notna()&X.notna()&(vol>.005)
    return ok&(qv.where(ok).rank(axis=1,ascending=False)<=n)
def cap(w,g=1.0,mx=.10):
    w=w.fillna(0).clip(-mx,mx);G=w.abs().sum(axis=1)
    return w.mul((g/G.where(G>g)).fillna(1),axis=0)
def neutral(score,u,q=.2,g=1.0,mx=.10):
    s=score.where(u&vol.notna());p=s.rank(axis=1,pct=True);n=s.notna().sum(axis=1)
    iv=1/vol
    L=iv.where(p>1-q);S=iv.where(p<=q)
    L=L.div(L.sum(axis=1),axis=0)*g/2;S=S.div(S.sum(axis=1),axis=0)*g/2
    w=L.fillna(0).clip(upper=mx)-S.fillna(0).clip(upper=mx)
    return w.where(n>=15,0)
def run(W,cost=15e-4,band=.0,every=1,fund=True):
    W=W.reindex(columns=C.columns).fillna(0).values;Rn=R.fillna(0).values;Fn=F.values if fund else 0*F.values;px=X.notna().values
    w=np.zeros(W.shape[1]);out=[];to=[];gross=[]
    for i in range(len(idx)-1):
        if i%every==0:
            t=np.where(px[i],W[i],0);d=t-w;d[(np.abs(d)<band)&(t!=0)]=0
        else:d=np.where(px[i],0,-w)
        tr=np.abs(d).sum();w=w+d;gross.append(np.abs(w).sum())
        pnl=(w*Rn[i]).sum()-(w*Fn[i]).sum()-tr*cost
        w=w*(1+Rn[i])/(1+pnl);out.append(pnl);to.append(tr)
    return pd.Series(out,idx[:-1]),np.mean(to),np.mean(gross)
P={'TRAIN 21-23':('2021-01-01','2023-12-31'),'VAL 24-25H1':('2024-01-01','2025-06-30'),'OOS 25H2-26':('2025-07-01','2026-12-31'),'3 derniers mois':('2026-09-28','2026-12-31')}
def st(x):
    e=(1+x).cumprod();return f"{x.mean()/x.std()*365**.5:5.2f} {100*(e.iloc[-1]-1):6.0f}% dd{100*(e/e.cummax().clip(lower=1)-1).min():4.0f}%"
def rep(name,W,**kw):
    x,to,g=run(W,**kw);b=r['BTCUSDT'].shift(-1).reindex(x.index)
    print(f"{name:26s}"+' | '.join(st(x[a:b_]) for a,b_ in P.values())+f" | to {to:.2f} gr {g:.2f} corrBTC {x.corr(b):.2f}",flush=True);return x
