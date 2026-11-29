import pandas as pd, numpy as np
FLAT=dict(minlen=3,maxlen=40,depth=.15,rise=.20,prior=26,wait=8,volx=1.2)
def flat_bases(w,start='2023-01-01',P=FLAT,verbose=False):
    """Variable-length flat base: the longest window ending at each week whose high-low depth is within P['depth'].
    Needs a prior advance and volume no higher than before. Returns list of dicts (distinct bases)."""
    H,L,C,V=w.High.values,w.Low.values,w.Close.values,w.Volume.values; n=len(w); found={}
    for e in range(P['prior']+P['minlen'],n):
        if w.index[e]<pd.Timestamp(start): continue
        best=None
        for ln in range(P['minlen'],P['maxlen']+1):
            s=e-ln+1
            if s<P['prior']: break
            hi,lo=H[s:e+1].max(),L[s:e+1].min()
            if (hi-lo)/hi<=P['depth']: best=(s,hi,lo)
            else: break   # longer windows only get deeper
        if not best: continue
        s,hi,lo=best; ln=e-s+1
        up=C[s]/C[s-P['prior']:s].min()-1; dry=np.median(V[s:e+1])/np.median(V[s-P['prior']:s])
        # distinct base = same pivot high; keep the longest window ending latest
        key=(round(hi,2))
        wk=w.index[s:e+1]; hi_i=s+int(np.argmax(H[s:e+1]))
        cand=dict(start=w.index[s],end=w.index[e],len=ln,pivot=hi,low=lo,depth=(hi-lo)/hi*100,rise=up*100,dry=dry,s=s,e=e,hi_i=hi_i,
                  tight3=(C[e-2:e+1].max()/C[e-2:e+1].min()-1)<=.03 if ln>=3 else False)
        if key not in found or cand['e']>=found[key]['e']: found[key]=cand
    out=sorted(found.values(),key=lambda d:d['start'])
    res=[]
    for b in out:
        ok_up=b['rise']>=P['rise']*100; ok_dry=b['dry']<=1.0
        brk=None
        for k in range(b['e']+1,min(b['e']+1+P['wait'],n)):
            if C[k]>b['pivot']: brk=k;break
            if C[k]<b['low']*0.97: break   # base failed before breaking out
        r=dict(b); r.update(ok_up=ok_up,ok_dry=ok_dry,brk=brk)
        if brk is not None:
            avg=pd.Series(V).shift(1).rolling(10).mean().values[brk]; r['volx']=V[brk]/avg; r['entry']=C[brk]
            for h in (4,12):
                r[f'r{h}']=(C[brk+h]/C[brk]-1)*100 if brk+h<n else None
        res.append(r)
    return res
if __name__=="__main__":
    w=pd.read_pickle('snap_w.pkl'); res=flat_bases(w)
    print(len(res),'candidate windows (depth<=15%, any length >=3 wk)')
    for r in res:
        print(r['start'].date(),'->',r['end'].date(),f"{r['len']}wk depth {r['depth']:.0f}% pivot {r['pivot']:.2f} prior rise {r['rise']:+.0f}% {'UP-OK' if r['ok_up'] else 'no-uptrend'} vol-vs-before {r['dry']:.2f}x {'dry' if r['ok_dry'] else 'not dry'} tight3={r['tight3']}",
              ('BREAK '+w.index[r['brk']].strftime('%d %b %y')+f" vol {r['volx']:.1f}x ret4 {r['r4'] if r['r4'] is None else round(r['r4'],1)} ret12 {r['r12'] if r['r12'] is None else round(r['r12'],1)}") if r['brk'] is not None else 'no breakout in 8 wk')

def distinct(res):
    """Keep real base candidates only (prior advance + volume not higher than before), one per base (longest window when windows overlap)."""
    ok=[r for r in res if r['ok_up'] and r['ok_dry']]; ok.sort(key=lambda r:r['s']); out=[]
    for r in ok:
        if out and r['s']<=out[-1]['e']:
            if r['len']>=out[-1]['len']: out[-1]=r
        else: out.append(r)
    return out
def status(w,r,P=FLAT):
    n=len(w); C=w.Close.values
    if r['brk'] is not None: return 'break'
    for k in range(r['e']+1,min(r['e']+1+P['wait'],n)):
        if C[k]<r['low']*0.97: return 'broke down'
    return 'no breakout' if r['e']+P['wait']<n else 'forming'
