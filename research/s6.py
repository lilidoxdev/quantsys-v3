import sys;sys.path.insert(0,sys.argv[1]);exec(open(sys.argv[1]+'/bt.py').read())
import core
tf=[s for s in C if s[:-4] in set('XAU XAG XPT XPD PAXG XAUT TSLA NVDA AAPL GOOGL AMZN META MSFT COIN MSTR HOOD CRCL QQQ SPY INTC PLTR MU SNDK TSM AMD CL BZ NATGAS COPPER EWY EWJ SPCX SKHYNIX SAMSUNG BABA ORCL AVGO NFLX'.split())]
print(len(tf),[(s,str(C[s].first_valid_index())[:10]) for s in tf])
W=core.targets(C,Q);keep=[s for s in C if s not in tf];a=rep('avec',W,band=.0025)
b=rep('sans actions/or',core.targets(C[keep],Q[keep]).reindex(columns=C.columns).fillna(0),band=.0025)
for c in (5e-4,10e-4,15e-4):rep(f'cout {c*1e4:.0f}bp',W,band=.0025,cost=c)
for n,x in (('avec',a),('sans',b)):print(n,((1+x['2026':]).resample('QE').prod()-1).mul(100).round(1).tolist())
print('contribution brute actions/or 2026',(W[tf]*R[tf]).loc['2026':].sum().sum(),'crypto',(W[keep]*R[keep]).loc['2026':].sum().sum())
