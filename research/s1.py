import sys;exec(open(sys.argv[1]+'/bt.py').read())
print(C.shape,idx[0],idx[-1]);print('%26s'%''+' | '.join(P))
u=universe();print('taille univers',u.sum(axis=1).resample('YE').mean().round().to_dict())
m=lambda n:(C/C.shift(n)-1)/(vol*n**.5)
xs=sum(m(n).where(u).rank(axis=1,pct=True) for n in (7,14,30))/3
tr=sum(np.sign(C/C.shift(n)-1) for n in (10,20,40,80))/4
rv=-m(1)
ca=-Fk.rolling(7,min_periods=5).mean()
iv=(1/vol).where(u);iv=iv.div(iv.sum(axis=1),axis=0)
btc=pd.DataFrame(0.,idx,C.columns);btc['BTCUSDT']=1
z={}
rep('BTC achat/conservation',btc)
def topk(k=5):
    s=(C/C.shift(30)-1).where(u);return ((s.rank(axis=1,ascending=False)<=k)&(s>0))*(1/k)
rep('V2 actuelle (univers PIT)',topk())
z['tend_LS']=rep('tendance long/short',cap(iv*tr))
z['tend_L']=rep('tendance long seul',cap((iv*tr).clip(lower=0)))
z['tend_S']=rep('tendance short seul',cap((iv*tr).clip(upper=0)))
z['xs']=rep('force relative neutre',neutral(xs,u))
rep('  idem hebdo',neutral(xs,u),every=7)
z['rev']=rep('retour moyenne 1j neutre',neutral(rv,u))
rep('  idem sans frais',neutral(rv,u),cost=0)
z['carry']=rep('funding (carry) neutre',neutral(ca,u))
rep('  idem hebdo',neutral(ca,u),every=7)
print(pd.DataFrame(z).corr().round(2))
