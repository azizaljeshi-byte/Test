import pickle,pandas as pd,numpy as np,matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.dates as md
from matplotlib.patches import Rectangle
src=open('candle.py').read().split("def make")[0].replace("matplotlib.use('Agg'); import matplotlib.pyplot as plt","").replace("from matplotlib.patches import Rectangle","")
exec(src)
def weekly(t):
    d=cache[t][['Open','High','Low','Close','Volume']].loc[:'2026-11-06']
    n=pd.DataFrame([x.split(',') for x in NEW[t].split()],columns=['d','Open','High','Low','Close','Volume']).astype({'Open':float,'High':float,'Low':float,'Close':float,'Volume':float}); n.index=pd.to_datetime(n.d); n=n.drop(columns='d')
    return pd.concat([d,n]).resample('W-FRI').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'}).dropna()
def qtwo():
    r=[x.split(',') for x in open('qtwo_w.txt').read().split()]
    df=pd.DataFrame(r,columns=['d','Open','High','Low','Close','Volume']).astype({'Open':float,'High':float,'Low':float,'Close':float,'Volume':float})
    df.index=pd.to_datetime('20'+df.d)+pd.Timedelta(days=4); df=df.drop(columns='d'); df['Volume']*=1e4; return df
# ---- the rule (every number is a proposal to test) ----
P=dict(win=3,gap=(5,16),match=.05,rise=.08,decline=.15,lookback=26,wait=12)
def find(w):
    L=w.Low.values; n=len(w); out=[]
    sw=[i for i in range(P['win'],n-P['win']) if L[i]==L[i-P['win']:i+P['win']+1].min()]
    for a in sw:
        for b in sw:
            if not P['gap'][0]<=b-a<=P['gap'][1]: continue
            if abs(L[b]/L[a]-1)>P['match']: continue
            mid=w.High.iloc[a:b+1].max(); mi=a+int(np.argmax(w.High.values[a:b+1]))
            if mid/min(L[a],L[b])-1<P['rise']: continue
            hi=w.High.iloc[max(0,a-P['lookback']):a].max()
            if not (w.Close.iloc[a]<=hi*(1-P['decline'])): continue
            for k in range(b+1,min(n,b+1+P['wait'])):
                if w.Low.iloc[b+1:k+1].min()<min(L[a],L[b])*(1-P['match']): break      # a third, lower low breaks the W
                if w.Close.iloc[k]>mid:
                    v10=w.Volume.iloc[max(0,k-10):k].mean(); dry=w.Volume.iloc[max(b-1,0):b+2].mean()<=w.Volume.iloc[max(a-1,0):a+2].mean()
                    e=w.Close.iloc[k]; ret=lambda h:(w.Close.iloc[k+h]/e-1)*100 if k+h<n else np.nan
                    out.append(dict(low1=w.index[a],low2=w.index[b],mid=mid,mid_wk=w.index[mi],break_wk=w.index[k],entry=e,weeks_base=b-a,low2_vs_low1=(L[b]/L[a]-1)*100,dry_volume=dry,
                        break_vol_x=w.Volume.iloc[k]/v10,r4=ret(4),r12=ret(12),r26=ret(26),dd4=(w.Low.iloc[k+1:k+5].min()/e-1)*100 if k+1<n else np.nan,k=k,a=a,b=b)); break
    # one signal per breakout week: keep the tightest pair
    seen={}; 
    for o in sorted(out,key=lambda o:abs(o['low2_vs_low1'])): seen.setdefault(o['break_wk'],o)
    return sorted(seen.values(),key=lambda o:o['k'])
data={'EXR':weekly('EXR'),'DIS':weekly('DIS'),'QTWO':qtwo()}
res={t:find(w) for t,w in data.items()}
rows=[]
for t,r in res.items():
    print(t,len(data[t]),'weeks',data[t].index[0].date(),'->',data[t].index[-1].date(),'| double bottoms with breakout:',len(r))
    for o in r: print('  low1',o['low1'].date(),'low2',o['low2'].date(),f"({o['weeks_base']}wk, 2nd low {o['low2_vs_low1']:+.1f}%)",'mid',round(o['mid'],1),'break',o['break_wk'].date(),'@',round(o['entry'],1),'volx',round(o['break_vol_x'],2),'dry2nd',o['dry_volume'],'| 4w',round(o['r4'],1),'12w',round(o['r12'],1),'26w',round(o['r26'],1),'dd4',round(o['dd4'],1)); rows.append((t,o))
pickle.dump((data,res),open('dbl.pkl','wb'))
