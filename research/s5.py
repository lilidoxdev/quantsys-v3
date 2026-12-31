# Reproduction simplifiee d'AdaptiveTrend (tendance intraday + stop suiveur ATR, 70/30), barres 4h
import sys;sys.path.insert(0,sys.argv[1]);exec(open(sys.argv[1]+'/bt.py').read())
import core
u,v=core.universe(C,Q,core.P);A=C4.ffill(limit=6);t4=A.index
U=u.reindex(t4+pd.Timedelta('4h'),method='ffill').fillna(False).astype(bool).values
ret=A.pct_change(fill_method=None);atr=ret.abs().ewm(span=42).mean();V=(ret.rolling(180,min_periods=90).std()*(6*365)**.5).values
Fb=f.assign(b=f.t.dt.floor('4h')).groupby(['b','s']).fr.sum().unstack().reindex(index=t4,columns=A.columns).fillna(0).values
P0=A.values;Rn=np.nan_to_num(ret.shift(-1).values);at=atr.values
def sim(L,K,cost,ls=(.7,.3),lag=1):
    mom=(A/A.shift(L)-1).values/(at*L**.5);pos=np.zeros(P0.shape[1]);ext=np.zeros_like(pos);w=np.zeros_like(pos);out=[];tq=[np.zeros_like(pos)]*(lag+1)
    for i in range(len(t4)-1):
        p=P0[i];ok=U[i]&np.isfinite(p)&np.isfinite(mom[i])&(V[i]>0)
        ext=np.where(pos>0,np.fmax(ext,p),np.where(pos<0,np.fmin(ext,p),p))
        stop=((pos>0)&(p<ext*(1-K*at[i])))|((pos<0)&(p>ext*(1+K*at[i])))|~ok
        pos=np.where(stop,0,pos);new=(pos==0)&ok&~stop
        pos=np.where(new&(mom[i]>1),1,np.where(new&(mom[i]<-1),-1,pos));ext=np.where(new,p,ext)
        s=np.where(pos!=0,pos*np.where(pos>0,ls[0],ls[1])*2*.30/np.where(V[i]>0,V[i],9)/40,0);g=np.abs(s).sum();s=s*min(1,1.5/g) if g else s
        tq=tq[1:]+[s];t=tq[0];d=t-w;d=np.where((np.abs(d)<.003)&(t!=0)&(w!=0)&(np.sign(t)==np.sign(w)),0,d)
        w=w+d;pnl=(w*Rn[i]).sum()-(w*Fb[i+1]).sum()-np.abs(d).sum()*cost;w=w*(1+Rn[i])/(1+pnl);out.append(pnl)
    x=pd.Series(out,t4[1:]);return (1+x).resample('D').prod()-1
print('%30s'%''+' | '.join(P))
for L in (30,60,120):
    for K in (4,8):
        for c in (4e-4,15e-4):
            x=sim(L,K,c);print(f"mom {L*4}h stop {K}ATR frais {c*1e4:.0f}bp ".ljust(32)+' | '.join(st(x[a:b]) for a,b in P.values()),flush=True)
