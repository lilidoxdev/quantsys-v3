import sys;sys.path.insert(0,sys.argv[1]);exec(open(sys.argv[1]+'/bt.py').read())
import core;print('%26s'%''+' | '.join(P))
W=core.targets(C,Q);x=rep('REFERENCE',W);rep('zone morte 0,25%',W,band=.0025);b=rep('zone morte 0,5%',W,band=.005)
rep('frais 30bps',W,band=.0025,cost=30e-4);rep('retard +1 jour',W.shift(1),band=.0025);rep('retard +2 jours',W.shift(2),band=.0025)
for n,p in {'univers 30':dict(top_n=30),'univers 100':dict(top_n=100),'vol min 20M$':dict(min_quote_vol=2e7),'sans lissage':dict(smooth=1),'lissage 10':dict(smooth=10),'cap 5%':dict(cap=.05),'quantile 30%':dict(quantile=.3),'vol cible 25%':dict(target_vol=.25,max_gross=2.,max_scale=3.)}.items():rep(n,core.targets(C,Q,p),band=.0025)
y,to,g=run(W,band=.0025);y=y['2021':]
print({k:round(100*v,1) for k,v in ((1+y).groupby(y.index.year).prod()-1).items()})
print('sharpe total',y.mean()/y.std()*365**.5,'positions/j',(W.loc['2026':]!=0).sum(axis=1).mean(),'mois positifs',((1+y).resample('ME').prod()>1).mean())
rng=np.random.default_rng(0);v=y.values;n=len(v);s=[]
for _ in range(3000):
    i=(rng.integers(0,n,n//20+1)[:,None]+np.arange(20)).ravel()[:n]%n;q=v[i];s.append(q.mean()/q.std()*365**.5)
print('Sharpe IC90',np.percentile(s,[5,95]).round(2),'P(<=0)',np.mean(np.array(s)<=0))
w7=(1+y).rolling(7).apply(np.prod,raw=True)-1;print('7 jours: p5/p50/p95',w7.quantile([.05,.5,.95]).mul(100).round(2).tolist(),'semaines>0',(w7>0).mean())
y.to_csv(sys.argv[1]+'/ref.csv')
