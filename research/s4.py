import sys;sys.path.insert(0,sys.argv[1]);exec(open(sys.argv[1]+'/bt.py').read())
import core
p=core.P;u,v=core.universe(C,Q,p)
RR=C.pct_change(fill_method=None).fillna(0).values
def scale(raw,tv=.15,mg=1.5,ms=2.,sm=5):
    w=raw.fillna(0).rolling(sm,min_periods=1).mean().values;o=np.zeros_like(w)
    for i in range(40,len(w)):
        x=w[i];s=np.nan_to_num(RR[i-39:i+1]@x).std(ddof=1)*365**.5
        if s>0:
            x=x*min(tv/s,ms);g=np.abs(x).sum();o[i]=x*min(1,mg/g) if g else 0
    return pd.DataFrame(o,C.index,C.columns)
iv=(1/v).where(u);IV=iv.div(iv.sum(axis=1),axis=0)
T=core.trend(C,u,v,p);X_=core.relative(C,u,v,p)
def don(ns=(5,10,20,30,60,90,150)):
    tot=0
    for n in ns:
        hi=C.rolling(n,min_periods=n).max();lo=C.rolling(n,min_periods=n).min();mid=(hi+lo)/2
        s=pd.DataFrame(np.nan,C.index,C.columns);s[C>=hi]=1;s[C<=lo]=-1
        s=s.ffill(limit=n);s=s.where(~((s==1)&(C<mid))&~((s==-1)&(C>mid)),0);tot=tot+s.fillna(0)
    return tot/len(ns)
D_=(IV*don()).fillna(0).clip(-.1,.1)
# momentum residuel (hors marche)
rr=C.pct_change(fill_method=None);m=rr.where(u).mean(axis=1)
b=rr.rolling(60,min_periods=30).cov(m).div(m.rolling(60,min_periods=30).var(),axis=0)
res=rr.sub(b.shift(1).mul(m,axis=0));sc=sum((res.rolling(n,min_periods=n//2).sum()/(res.rolling(30,min_periods=20).std()*n**.5)).where(u).rank(axis=1,pct=True) for n in (7,14,30))
RM=neutral(sc,u)
# portage : funding moyen 7 j, on recoit
CA=neutral(-Fk.rolling(7).mean(),u)
lo=T.clip(lower=0);sh=T.clip(upper=0)
S={'REFERENCE':(T+X_)/2,'tendance seule':T,'force relative seule':X_,'Donchian (papier SFI)':D_,'Donchian+force rel.':(D_+X_)/2,'Donchian+tend+fr':(D_+T)/4+X_/2,
 'momentum residuel':RM,'tend+residuel':(T+RM)/2,'ref 80% + portage 20%':.4*(T+X_)+.2*CA,'tend 70/30 long/short':1.4*lo+.6*sh,'tendance long seul':lo,
 'tend lente 20/60/120':(IV*sum(np.sign(C/C.shift(n)-1) for n in (20,60,120))/3).fillna(0).clip(-.1,.1)}
print('%26s'%''+' | '.join(P));out={}
for n,x in S.items():
    W=scale(x);out[n]=rep(n,W,band=.0025);rep('   frais 30bps',W,band=.0025,cost=30e-4)
R0=S['REFERENCE']
for n,k in {'ref vol 20%':dict(tv=.2,mg=2.,ms=3.),'ref vol 25%':dict(tv=.25,mg=2.5,ms=3.5),'ref vol 35%':dict(tv=.35,mg=3.5,ms=5.)}.items():out[n]=rep(n,scale(R0,**k),band=.0025)
W=scale(R0)
def rband(W,h):
    A=W.values;o=np.zeros_like(A);w=np.zeros(A.shape[1])
    for i in range(len(A)):
        t=A[i];ch=(np.abs(t-w)>h*np.maximum(np.abs(w),1e-9))|(t==0);w=np.where(ch,t,w);o[i]=w
    return pd.DataFrame(o,W.index,W.columns)
for h in (.2,.4):out[f'bande relative {h}']=rep(f'bande relative {h:.0%}',rband(W,h))
a=out['REFERENCE']['2021':]
print('\nannee par annee');print(pd.DataFrame({n:(1+x['2021':]).groupby(x['2021':].index.year).prod()-1 for n,x in out.items()}).mul(100).round(0).T.to_string())
# ecart de Sharpe vs reference, bootstrap par blocs
rng=np.random.default_rng(0);N=len(a);I=[(rng.integers(0,N,N//20+1)[:,None]+np.arange(20)).ravel()[:N]%N for _ in range(1500)]
sh_=lambda q:q.mean()/q.std()*365**.5
for n,x in out.items():
    q=x['2021':].values;d=np.array([sh_(q[i])-sh_(a.values[i]) for i in I]);print(f"{n:26s} Sharpe {sh_(q):.2f} ecart {sh_(q)-sh_(a):+.2f} P(ecart>0) {np.mean(d>0):.2f}")
