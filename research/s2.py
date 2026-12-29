import sys;exec(open(sys.argv[1]+'/s1.py').read().split("z={}")[0])
sm=lambda W,n=5:W.fillna(0).rolling(n,min_periods=1).mean()
T=sm(cap(iv*tr));XS=sm(neutral(xs,u));CA=sm(neutral(ca,u))
lv=sm(neutral(-vol,u));
xs2=(C/C.shift(30)-1).where(u).rank(axis=1,pct=True)
al=u.astype(float).drop(columns='BTCUSDT').reindex(columns=C.columns).fillna(0);al=-al.div(al.sum(axis=1).clip(lower=1),axis=0)*.5;al['BTCUSDT']=.5
a={}
a['T']=rep('tendance L/S lisse5',T);a['XS']=rep('force rel. lisse5',XS);a['CA']=rep('carry lisse5',CA)
a['LV']=rep('basse vol neutre',lv);a['AL']=rep('long BTC / short alts',al)
def vt(W,tv=.15):   # scale book to target vol from its own trailing covariance (known data)
    b=(W.shift(1)*r.reindex(columns=W.columns)).sum(axis=1);v=b.rolling(40,min_periods=20).std()*365**.5
    return W.mul((tv/v).clip(upper=2).fillna(0),axis=0)
c1=(T+XS)/2;c3=(T+XS+CA)/3
rep('T+XS',c1);x=rep('T+XS+CA',c3);rep('T+XS+CA vol15%',cap(vt(c3),1.5));rep('  frais x2',cap(vt(c3),1.5),cost=30e-4)
rep('T+XS vol15%',cap(vt(c1),1.5));rep('XS+CA vol15%',cap(vt((XS+CA)/2),1.5))
print(pd.DataFrame(a).corr().round(2))
y=run(cap(vt(c3),1.5))[0];print(((1+y).groupby(y.index.year).prod()-1).mul(100).round(1).to_dict())
