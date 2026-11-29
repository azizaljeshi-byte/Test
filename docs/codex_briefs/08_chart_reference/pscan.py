import pickle,pandas as pd,numpy as np,matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.dates as md
from matplotlib.patches import Rectangle
src=open('candles.py').read().split("def zones")[0]; exec(src)          # weekly(t), FR, spy, e
find_src=open('dbl.py').read(); exec("P=dict"+find_src.split("P=dict")[1].split("data={")[0])   # P and find()
G,R,N,PU,OR='#1e8e5a','#c0392b','#1d2d4c','#7a4bbf','#e08a1e'
CUPS={}
COMPACT=False
CUP=dict(cup_len=(10,104),depth=(.10,.35),rim_gap=.05,handle_len=(1,6),handle_depth=.12)
def cup(w):
    """first-version cup with handle on weekly candles; returns the latest pattern or None"""
    H=w.High.values; L=w.Low.values; C=w.Close.values; V=w.Volume.values; n=len(w); best=None
    for k in sorted(range(n-1,max(n-60,12),-1),key=lambda q:-H[q]):                      # k = right rim (highest high before the handle)
        if H[k]!=H[k:].max() : continue
        hl=n-1-k
        if not CUP['handle_len'][0]<=hl<=CUP['handle_len'][1]: continue
        hd=(H[k]-L[k+1:].min())/H[k] if hl>0 else 0
        if hd>CUP['handle_depth']: continue
        for i in range(k-CUP['cup_len'][0],max(k-CUP['cup_len'][1],0),-1):    # i = left rim
            if H[i]!=H[max(0,i-6):i+7].max(): continue
            if abs(H[k]/H[i]-1)>CUP['rim_gap']: continue
            if H[i:k+1].max()>max(H[i],H[k])*(1+CUP['rim_gap']): continue   # the rims are the highs of the cup: nothing inside may stand clearly above them
            j=i+int(np.argmin(L[i:k+1])); d=(H[i]-L[j])/H[i]
            if not CUP['depth'][0]<=d<=CUP['depth'][1]: continue
            if not (j-i>=3 and k-j>=3): continue
            hv=V[k+1:].mean() if hl>0 else np.nan; cv=V[i:k+1].mean()
            best=dict(i=i,j=j,k=k,pivot=H[k],cup_wk=k-i,cup_depth=d*100,handle_wk=hl,handle_depth=hd*100,dry=bool(hv<cv) if hl>0 else None,vol_x=hv/cv if hl>0 else np.nan,triggered=bool(C[-1]>H[k]))
            return best
    return None

# ---- cup with handle, read from the book (How to Read Charts Like a Pro, pp.112-117) ----
# every number is a BAND, not a wall: inside the book's range = fits; just outside = "near the edge" (still counts, flagged); far outside = no
BOOK=dict(
 len=((7,65),(5,80)),            # weeks: "from 7 to 65, most 3 to 6 months"
 depth=((.12,.33),(.08,.40)),    # peak to low of the cup: "12-15% up to 33%"
 recover=((.90,9),(.70,9)),      # right side comes back up to near the left high (share of the fall regained)
 over=((-9,.08),(-9,.15)),     # the right rim must not stand far above the left one (then it is a plain advance, not a cup)
 uptrend=((.30,9),(.20,9)),      # at least 30% rise before the base
 hdrop=((0,.12),(0,.17)),        # handle pullback "8-12%"
 hlen=((2,8),(1,12)),            # handle "more than one or two weeks" (1-2 week handles exist)
 half_tol=.15, ma_tol=.03, up_back=104)   # prior rise = rim high over the lowest low of the run before it (up to 104 weeks back)       # handle low may sit this share of the depth under the mid-point; closes may sit this far under the 10-week line
def _band(v,key):
    (a,b),(c,d)=BOOK[key]
    return 2 if a<=v<=b else (1 if c<=v<=d else 0)
def cups_all(w):
    """every cup with handle in the history, read by the book with soft edges. Needs the right side's first weekly close above the handle high to be a BUY."""
    H=w.High.values; L=w.Low.values; C=w.Close.values; V=w.Volume.values; n=len(w); MA=w.Close.rolling(10).mean().values; cands=[]
    for k in range(8,n-1):
        if H[k]!=H[max(0,k-4):k+1].max(): continue
        p=next((q for q in range(k+1,n) if H[q]>H[k]),None)
        end=p if p is not None else n; hl=end-k-1
        if hl<1 or hl>BOOK['hlen'][1][1]: continue
        buy=None
        if p is not None:
            buy=next((q for q in range(p,min(p+8,n)) if C[q]>H[k]),None)
            if buy is None: continue
        hlow=L[k+1:end].min(); hd=(H[k]-hlow)/H[k]
        hma=[C[q]/MA[q]-1 for q in range(k+1,end) if MA[q]==MA[q]]; mworst=min(hma) if hma else 0
        best=None
        for i in range(k-5,max(k-BOOK['len'][1][1],3)-1,-1):
            j=i+int(np.argmin(L[i:k+1])); peak=max(H[i],H[k]); low=L[j]
            if not (j-i>=3 and k-j>=3): continue
            if H[i]!=H[max(0,i-4):j+1].max(): continue
            if H[i:k+1].max()>peak*1.03: continue
            d=(peak-low)/peak; rec=(H[k]-low)/(H[i]-low); mid=(peak+low)/2
            up=(H[i]/L[max(0,i-BOOK['up_back']):i+1].min()-1) if i>=26 else None
            st=dict(len=_band(k-i,'len'),depth=_band(d,'depth'),recover=_band(rec,'recover'),over=_band(H[k]/H[i]-1,'over'),hdrop=_band(hd,'hdrop'),hlen=_band(hl,'hlen'),
                    half=2 if hlow>=mid else (1 if hlow>=mid-BOOK['half_tol']*(peak-low) else 0),
                    ma=2 if mworst>=0 else (1 if mworst>=-BOOK['ma_tol'] else 0))
            if up is not None: st['uptrend']=_band(up,'uptrend')
            if min(st.values())==0: continue
            sc=sum(st.values())
            if best is None or sc>best[0] or (sc==best[0] and (k-i)<(k-best[1])): best=(sc,i,j,d,rec,up,st,peak,low)
        if best is None: continue
        sc,i,j,d,rec,up,st,peak,low=best
        hv=V[k+1:end].mean(); cv=V[i:k+1].mean()
        near=[]
        lab=dict(len='cup length',depth='cup depth',recover='right side only partly back up',over='right rim well above the left one',hdrop='handle drop',hlen='handle length',half='handle low under the cup mid-point',ma='handle dips under the 10-week line',uptrend='prior rise')
        for kk,vv in st.items():
            if vv==1: near.append(lab[kk])
        if up is None: near.append('prior rise unknown (too little history)')
        cands.append(dict(i=i,j=j,k=k,pivot=H[k],cup_wk=k-i,cup_depth=d*100,handle_wk=hl,handle_depth=hd*100,dry=bool(hv<cv),vol_x=hv/cv,triggered=buy is not None,b=buy,
                          buy_volx=(V[buy]/V[max(0,buy-10):buy].mean() if buy is not None else None),rec=rec*100,up=(up*100 if up is not None else None),near=near,score=sc))
    out=[]
    for i_ in sorted({c['i'] for c in cands}):
        cs=[c for c in cands if c['i']==i_]; first=min((c['b'] if c['b'] is not None else 10**6) for c in cs)
        cs=[c for c in cs if c['k']<first]
        out.append(max(cs,key=lambda c:(c['pivot'],-c['k'])) if cs else min(cands,key=lambda c:c['k']))
    # one cup per handle: if two share a right rim keep the better-scoring (tighter on ties)
    byk={}
    for c in out:
        o=byk.get(c['k'])
        if o is None or (c['score'],-c['cup_wk'])>(o['score'],-o['cup_wk']): byk[c['k']]=c
    return sorted(byk.values(),key=lambda c:c['k'])

def spy_ohlc():
    rows=[x.split(',') for x in open('spy_ohlc.txt').read().split()]
    d=pd.DataFrame(rows,columns=['d','Open','High','Low','Close']).astype({'Open':float,'High':float,'Low':float,'Close':float})
    d.index=pd.to_datetime('20'+d.d)+pd.Timedelta(days=4); return d.drop(columns='d')
def episodes(c,lo=.05):
    """market drops measured on weekly closes: peak -> trough, until a new high"""
    out=[]; peak=c.iloc[0]; pk=c.index[0]; tr=peak; tk=pk; open_=False
    for dt,p in c.items():
        if p>=peak:
            if open_ and (tr/peak-1)<=-lo: out.append((pk,tk,tr/peak-1))
            peak,pk,tr,tk,open_=p,dt,p,dt,False
        else:
            open_=True
            if p<tr: tr,tk=p,dt
    if open_ and (tr/peak-1)<=-lo: out.append((pk,tk,tr/peak-1))
    return out

FLATS={}
PRIORITY=['cup with handle','double bottom','flat base']   # most specific first; a new pattern is added here
def resolve(w,x,t):
    """Pattern reader: gather every pattern found, and where several describe the same stretch keep the highest-priority one
    and note the others on it. Returns (dbs, cups, flats, hide, notes)."""
    dbs=[o for o in find(w) if o['break_wk']>=x.index[0]]
    cups=[]
    if CUPS.get(t):
        for asof,txt,off in CUPS[t]:
            pp=cup(w if asof is None else w.loc[:asof])
            if pp and w.index[pp['i']]>=x.index[0]-pd.Timedelta(days=1): cups.append((pp,txt,off))
    else:
        offs=[(-40,40),(-80,70),(60,130),(-40,95),(0,40),(0,85)]
        for n_,pp in enumerate(c_ for c_ in cups_all(w) if w.index[c_['i']]>=x.index[0]-pd.Timedelta(days=1)): cups.append((pp,None,offs[n_%6]))
    fl=FLATS.get(t)
    if fl is None:
        import flat; fl=flat.distinct(flat.flat_bases(w))
        for b_ in fl: b_['status']=flat.status(w,b_)
        FLATS[t]=fl
    fl=[b_ for b_ in fl if b_['end']>=x.index[0]]
    ix=w.index; items=[]
    for n_,o in enumerate(dbs): items.append(dict(k=('db',n_),name='double bottom',s=o['low1'],e=o['break_wk']))
    for n_,(p_,txt,off) in enumerate(cups): items.append(dict(k=('cup',n_),name='cup with handle',forming=(p_.get('b') is None and p_.get('triggered') is False),s=ix[p_['i']],e=ix[p_['b'] if p_.get('b') is not None else min(p_['k']+p_['handle_wk'],len(ix)-1)]))
    for n_,b_ in enumerate(fl): items.append(dict(k=('flat',n_),name='flat base',s=b_['start'],e=(ix[b_['brk']] if b_['brk'] is not None else b_['end'])))
    items.sort(key=lambda d:(PRIORITY.index(d['name']),0 if d.get('forming') else 1,(d['e']-d['s']).days)); hide=set(); notes={}
    def ov(a,b):
        inter=(min(a['e'],b['e'])-max(a['s'],b['s'])).days
        if inter<=0: return False
        short=max(1,min((a['e']-a['s']).days,(b['e']-b['s']).days))
        return inter/short>=(.85 if a['name']==b['name'] else .5)   # the same pattern hides another only when one sits inside the other
    for i_,a in enumerate(items):
        if a['k'] in hide: continue
        for b in items[i_+1:]:
            if b['k'] not in hide and ov(a,b): hide.add(b['k']); notes.setdefault(a['k'],[]).append((('a longer ' if (b['e']-b['s'])>(a['e']-a['s']) else 'a shorter ')+b['name']) if a['name']==b['name'] else b['name'])
    notes={k:'also reads as: '+', '.join(sorted(set(v))) for k,v in notes.items()}
    return dbs,cups,fl,hide,notes
def chart(t,name,months=24,note=None,pull=False):
    w=weekly(t); x=w.iloc[-int(months*4.33):]; fig,axs=plt.subplots(5,1,figsize=(12,13.6),sharex=True,gridspec_kw={'height_ratios':[1.5,.55,3.2,1,1]}); m,e_,a,v,r=axs; Wd=3.6
    for dt,q in x.iterrows():
        c=G if q.Close>=q.Open else R; a.plot([dt,dt],[q.Low,q.High],color=c,lw=1); a.add_patch(Rectangle((md.date2num(dt)-Wd/2,min(q.Open,q.Close)),Wd,max(abs(q.Close-q.Open),.0001),color=c))
    avg=w.Volume.shift(1).rolling(10).mean().loc[x.index]; ratio=(x.Volume/avg)
    S=spy_ohlc(); S=S.loc[x.index[0]-pd.Timedelta(days=3):]; eps=[ep for ep in episodes(spy_ohlc().Close) if ep[1]>=x.index[0]]
    for dt,q in S.iterrows():
        c=G if q.Close>=q.Open else R; m.plot([dt,dt],[q.Low,q.High],color=c,lw=.9); m.add_patch(Rectangle((md.date2num(dt)-Wd/2,min(q.Open,q.Close)),Wd,max(abs(q.Close-q.Open),.0001),color=c))
    m.plot(S.index,spy_ohlc().Close.rolling(40).mean().loc[S.index],color=OR,lw=1,label='40-week average')
    for pk,tk,dd in eps:
        big=dd<=-.10
        for q in (m,e_,a,v,r): q.axvspan(max(pk,x.index[0]),tk,color=('#c0392b' if big else '#e0a030'),alpha=(.13 if big else .09),lw=0)
        m.text(tk,S.Low.min()*0.985,f"{'CORRECTION' if big else 'pullback'} {dd*100:.0f}%",ha='center',va='top',fontsize=7.5,color=('#c0392b' if big else '#b07010'),fontweight='bold' if big else 'normal')
    sp_ret=(S.Close.iloc[-1]/S.Close.iloc[0]-1)*100; st_ret=(x.Close.iloc[-1]/x.Close.iloc[0]-1)*100
    m.set_title(f"S&P 500 (SPY) {sp_ret:+.0f}% vs {t} {st_ret:+.0f}% over this window | red = correction (10%+ fall from the peak), amber = pullback (5-10%)",fontsize=9,loc='left'); m.set_ylabel('S&P 500 ($)'); m.set_ylim(S.Low.min()*.94,S.High.max()*1.03)
    v.bar(x.index,x.Volume/1e6,width=5,color=[G if c>=o else R for c,o in zip(x.Close,x.Open)],alpha=.55)
    hi=x[(ratio>=1.2)&(ratio<2)]; sp=x[ratio>=2]
    v.bar(hi.index,hi.Volume/1e6,width=5,color=[G if c>=o else R for c,o in zip(hi.Close,hi.Open)],alpha=1,edgecolor='#e0a030',linewidth=1.6)
    v.bar(sp.index,sp.Volume/1e6,width=5,color=[G if c>=o else R for c,o in zip(sp.Close,sp.Open)],alpha=1,edgecolor='black',linewidth=2)
    for dt in list(hi.index)+list(sp.index):
        v.text(dt,x.Volume.loc[dt]/1e6*1.03,f"{ratio.loc[dt]:.1f}x",ha='center',va='bottom',fontsize=7,fontweight='bold' if dt in sp.index else 'normal')
    for dt in sp.index: a.scatter([dt],[x.Low.loc[dt]*.985],marker='*',color='black',s=70,zorder=7)
    v.plot(x.index,avg/1e6,color=N,lw=1.1,ls='--'); v.set_ylim(0,x.Volume.max()/1e6*1.35)
    from matplotlib.patches import Patch
    v.legend(handles=[Patch(fc='#aaa',ec='#e0a030',lw=1.6,label='above average (1.2x the 10-wk avg or more)'),Patch(fc='#aaa',ec='black',lw=2,label='volume spike (2x or more), star on the candle')],fontsize=7.5,loc='upper right',ncol=1)
    s=spy.reindex(w.index).ffill(); rs=(w.Close/s); rs=(rs/rs.dropna().iloc[0]*100); r.plot(x.index,rs.loc[x.index],color=R,lw=1.4); r.set_ylabel('Relative strength\n(vs S&P 500)')
    a.plot(x.index,w.Close.rolling(10).mean().loc[x.index],color=OR,lw=1,label='10-week average')
    labels=[]
    DBS,CUPL,FLL,HIDE,NOTES=resolve(w,x,t)
    for oi,o in enumerate(DBS):
        if ('db',oi) in HIDE: continue
        nt=('\n'+NOTES[('db',oi)]) if ('db',oi) in NOTES else ''
        for kk in ('low1','low2'): a.scatter([o[kk]],[w.Low.loc[o[kk]]*.985],marker='^',color=OR,s=70,zorder=6)
        a.hlines(o['mid'],o['mid_wk'],o['break_wk'],color=PU,lw=1.4,ls='--')
        a.annotate((f"BUY ${o['entry']:.0f} double bottom ({o['break_vol_x']:.1f}x vol){nt}" if COMPACT else f"BUY ${o['entry']:.0f}  (double bottom, W {o['weeks_base']} wk, break volume {o['break_vol_x']:.1f}x){nt}"),(o['break_wk'],o['entry']),xytext=(0,40),textcoords='offset points',ha='center',fontsize=8.5,color=PU,arrowprops=dict(arrowstyle='->',color=PU),bbox=dict(fc='white',ec=PU,lw=.6,pad=2)); labels.append('double bottom')
    cups=CUPL
    p=cups[-1][0] if cups else None
    vis_=0
    for ci_,(p_,txt,off) in enumerate(cups):
        if ('cup',ci_) in HIDE: continue
        vis_+=1
        if txt: txt=__import__('re').sub(r'^#\d+',f'#{vis_}',txt)
        ix=w.index; end=(ix[p_['b']] if p_.get('b') is not None else (ix[-1] if txt is None else ix[min(p_['k']+p_['handle_wk'],len(ix)-1)]))
        a.plot([ix[p_['i']],ix[p_['j']],ix[p_['k']]],[w.High.iloc[p_['i']],w.Low.iloc[p_['j']],w.High.iloc[p_['k']]],color=PU,lw=1.2,ls=':')
        for kk,m_ in (('i','o'),('j','^'),('k','o')): a.scatter([ix[p_[kk]]],[w.Low.iloc[p_[kk]]*.985 if kk=='j' else w.High.iloc[p_[kk]]*1.01],marker=m_,color=OR,s=60,zorder=6)
        a.hlines(p_['pivot'],ix[p_['k']],end+pd.Timedelta(days=14),color=PU,lw=1.4,ls='--')
        lo_=w.Low.iloc[p_['k']+1:p_['k']+p_['handle_wk']+1].min()
        a.add_patch(Rectangle((md.date2num(ix[p_['k']]),lo_),(end-ix[p_['k']]).days+4,p_['pivot']-lo_,fc=PU,alpha=.10,ec='none'))
        state='BUY: broke the pivot' if p_['triggered'] else 'forming: not a buy yet'
        head=(txt or f"CUP WITH HANDLE ({state})")+(' | '+NOTES[('cup',ci_)] if ('cup',ci_) in NOTES else '')
        a.annotate((f"CUP #{vis_}{'*' if p_.get('near') else ''}: "+('BUY ' if p_.get('b') is not None else 'forming, pivot ')+f"${p_['pivot']:.0f}"+((f" (low volume {p_['buy_volx']:.1f}x)" if p_['buy_volx']<1.2 else f" ({p_['buy_volx']:.1f}x vol)") if p_.get('b') is not None and p_.get('buy_volx') is not None else '')+((' | '+NOTES[('cup',ci_)].replace('also reads as: ','also: ')) if ('cup',ci_) in NOTES else '')+f"\n{p_['cup_wk']} wk, {p_['cup_depth']:.0f}% deep, handle {p_['handle_wk']} wk" if COMPACT else f"{head}\ncup {p_['cup_wk']} wk, {p_['cup_depth']:.0f}% deep | handle {p_['handle_wk']} wk, {p_['handle_depth']:.0f}% deep, volume {p_['vol_x']:.1f}x the cup's\nBUY above ${p_['pivot']:.1f} on volume at least 1.2x normal"+(f"\nfirst weekly close above the pivot = BUY ({p_['buy_volx']:.1f}x volume)" if p_.get('b') is not None else '')+("\nnear the book's edge: "+', '.join(p_['near']) if p_.get('near') else "\nevery book check inside its range")),(ix[p_['k']],p_['pivot']),xytext=off,textcoords='offset points',fontsize=(7.5 if COMPACT else 8.5),color=PU,ha='center',arrowprops=dict(arrowstyle='->',color=PU),bbox=dict(fc='white',ec=PU,lw=.6,pad=2)); labels.append('cup with handle')
    if pull:
        m10=w.Close.rolling(10).mean().iloc[-1]; lo_,hi_=m10*.98,m10*1.02; a.axhspan(lo_,hi_,color='#2f6fb0',alpha=.16)
        a.annotate(f"PULLBACK BUY ZONE ${lo_:.0f}-{hi_:.0f} (10-week average)\nonly while trend, RS and group stay strong",(x.index[-1],hi_),xytext=(-230,-95),textcoords='offset points',fontsize=8.5,color='#2f6fb0',ha='center',arrowprops=dict(arrowstyle='->',color='#2f6fb0'),bbox=dict(fc='white',ec='#2f6fb0',lw=.6,pad=2))
    for fn_,fb in enumerate(FLL,1):
        if ('flat',fn_-1) in HIDE: continue
        ix=w.index; stt=fb['status']; col='#2f6fb0'
        a.add_patch(Rectangle((md.date2num(fb['start'])-2,fb['low']),(fb['end']-fb['start']).days+4,fb['pivot']-fb['low'],fc=col,alpha=.14,ec=col,lw=.8))
        brk_dt=ix[fb['brk']] if fb['brk'] is not None else fb['end']+pd.Timedelta(days=14)
        a.hlines(fb['pivot'],fb['start'],brk_dt,color=col,lw=1.3,ls='--')
        if fb['brk'] is not None:
            vv=fb['volx']; good=vv>=1.2
            a.annotate(f"#{fn_} BUY ${fb['entry']:.2f} ({vv:.1f}x vol{'' if good else ', weak'})",(brk_dt,fb['entry']),xytext=(0,-34-(fn_%3)*14),textcoords='offset points',ha='center',va='top',fontsize=7.5,color=col,arrowprops=dict(arrowstyle='->',color=col),bbox=dict(fc='white',ec=col,lw=.6,pad=2))
        a.text(fb['start'],fb['pivot'],f"#{fn_}"+(' ('+NOTES[('flat',fn_-1)]+')' if ('flat',fn_-1) in NOTES else ''),fontsize=7.5,color=col,fontweight='bold',va='bottom',ha='left')
    a.annotate(f"{w.Close.iloc[-1]:.2f}",(x.index[-1],w.Close.iloc[-1]),xytext=(8,0),textcoords='offset points',fontsize=9)
    a.set_ylim(x.Low.min()*.96,max(x.High.max(),max([c_[0]['pivot'] for c_ in cups]) if cups else 0)*((1.22+.04*min(2,max(0,len(cups)-1))) if cups else 1.05)); a.set_xlim(x.index[0]-pd.Timedelta(days=8),x.index[-1]+pd.Timedelta(days=30))
    labels+=['flat base']*sum(1 for i_,b_ in enumerate(FLL) if ('flat',i_) not in HIDE)
    ttl=name+('  |  '+', '.join(sorted(set(labels)))+f' ({len(labels)} marked)' if labels else '  |  no pattern found')+(f'  |  {note}' if note else ''); a.set_title(ttl,fontsize=11,loc='left',wrap=True)
    a.scatter([],[],marker='^',color=OR,label='low / cup bottom'); a.add_patch(Rectangle((0,0),0,0,fc='#2f6fb0',alpha=.3,label='flat base (blue box), dashed = pivot')); a.plot([],[],color=PU,ls='--',label='breakout line (pivot)'); a.legend(fontsize=8,loc='upper left',ncol=3); a.set_ylabel('Price ($)'); v.set_ylabel('Shares/wk (M)')
    import earn
    er=[z for z in earn.rows(t) if x.index[0]-pd.Timedelta(days=3)<=z[0]<=x.index[-1]+pd.Timedelta(days=6)]
    if er:
        xs=[];ys=[]
        for fd,lab,eps_,yoy in er:
            wk=x.index[x.index.searchsorted(fd)] if fd<=x.index[-1] else x.index[-1]
            if yoy is None: e_.text(wk,0,f"{lab}\n${eps_:.2f}{'B' if earn.KIND.get(t) else ''}\nn/a",ha='center',va='center',fontsize=6.5,color='#888'); continue
            yc=max(min(yoy,38),-38); xs.append(wk); ys.append(yc); col=G if yoy>=0 else R
            e_.scatter([wk],[yc],color=col,s=34,zorder=4); e_.annotate(f"{lab} ${eps_:.2f}{'B' if earn.KIND.get(t) else ''}\n{yoy:+.0f}%",(wk,yc),xytext=(0,7 if yc>=0 else -7),textcoords='offset points',ha='center',va='bottom' if yc>=0 else 'top',fontsize=6.8,color=col,fontweight='bold')
        e_.plot(xs,ys,color='#888',lw=1,zorder=2); e_.axhline(0,color='#bbb',lw=.7)
        e_.set_ylim(-100,100); e_.set_yticks([]); e_.set_ylabel('Earnings\n(vs year ago)',fontsize=8)
        last=[z for z in er if z[3] is not None]
        if len(last)>=2: e_.set_title(f"Quarterly {'REVENUE (GAAP EPS mostly negative)' if earn.KIND.get(t) else 'EPS'} vs the same quarter a year earlier (SEC filings), placed on the report week. Latest: {last[-1][1]} {last[-1][3]:+.0f}%, before that {last[-2][3]:+.0f}%",fontsize=8,loc='left',pad=8)
    else: e_.text(.5,.5,'earnings: no data yet (unknown)',transform=e_.transAxes,ha='center',color='#888',fontsize=8); e_.set_yticks([])
    for q in axs: q.spines[['top','right']].set_visible(False)
    plt.tight_layout(); plt.savefig(f'{t}_pattern.png',dpi=140,bbox_inches='tight'); print(t,labels,p)

def scan(t,start='2023-01-01'):
    w=weekly(t); out={}
    for n in range(len(w)-190,len(w)+1):
        if n<60 or w.index[n-1]<pd.Timestamp(start): continue
        p=cup(w.iloc[:n])
        if p and w.index[p['i']]>=pd.Timestamp(start): out[(p['i'],p['j'])]=(w.index[n-1],p)
    res=[]
    for (asof,p) in out.values():
        k=p['k']; later=w.iloc[k+1:k+25]; brk=later[later.Close>p['pivot']]
        res.append((asof,p,brk.index[0] if len(brk) else None))
    # keep the last evaluation per left rim/bottom, drop overlapping duplicates (same right rim region)
    res.sort(key=lambda r:r[1]['k']); keep=[]
    for r_ in res:
        if keep and abs(r_[1]['i']-keep[-1][1]['i'])<4 and abs(r_[1]['j']-keep[-1][1]['j'])<4: keep[-1]=r_
        else: keep.append(r_)
    return w,keep
if __name__=="__main__":
    import sys; t=sys.argv[1]; w,keep=scan(t)
    for asof,p,b in keep: print(t,'asof',asof.date(),'rim',w.index[p['i']].date(),'bottom',w.index[p['j']].date(),'rim2',w.index[p['k']].date(),'pivot',round(p['pivot'],1),'cup',p['cup_wk'],'wk',round(p['cup_depth']),'% handle',p['handle_wk'],'wk',round(p['handle_depth'],1),'% volx',round(p['vol_x'],2),'first close above pivot:',b.date() if b is not None else None)
