"""Monthly point-in-time research engine. All returns decimal; costs per traded dollar."""
from dataclasses import dataclass, replace
import numpy as np
import pandas as pd

@dataclass(frozen=True)
class Config:
    cost_bps: float=20
    max_weight: float=.40
    target_vol: float=.15
    trend_months: int=10
    momentum_months: int=6
    vol_months: int=12
    max_age_days: int=460
    drawdown_trigger: float=.15
    risk_multiplier: float=.5
    initial: float=10000
    mode: str='combined'
    def __post_init__(self):
        if not (0<=self.cost_bps<1000 and 0<self.max_weight<=1 and self.target_vol>0 and 0<self.drawdown_trigger<1 and 0<=self.risk_multiplier<=1 and self.initial>0 and min(self.trend_months,self.momentum_months,self.vol_months)>=2 and self.max_age_days>0 and self.mode in {'combined','technical','fundamental','equal'}): raise ValueError('invalid configuration')

def validate(p,f,b):
    if p.empty or p.index.has_duplicates or not p.index.is_monotonic_increasing or not p.index.equals(p.index.to_period('M').to_timestamp('M')): raise ValueError('prices must have unique sorted month-end dates')
    if not p.index.to_period('M').equals(pd.period_range(p.index[0],p.index[-1],freq='M')): raise ValueError('missing monthly observations')
    if p.columns.has_duplicates or not np.isfinite(p.to_numpy()).all() or (p<=0).any().any(): raise ValueError('missing/nonpositive prices; do not silently drop delisted assets')
    if b.index.has_duplicates or not np.isfinite(b.to_numpy()).all() or (b<=-1).any(): raise ValueError('invalid benchmark')
    if f.empty or f[['ticker','period_end','available_date','source']].isna().any().any() or (f.available_date<f.period_end).any() or f.duplicated(['ticker','period_end','available_date']).any(): raise ValueError('invalid point-in-time filing records')
    if not set(f.ticker).issuperset(p.columns): raise ValueError('missing fundamentals for universe')

def latest_facts(f,ticker,asof,max_age):
    # Strict inequality: information dated on signal day is not assumed to be available at close.
    q=f[(f.ticker==ticker)&(f.available_date<asof)&(f.period_end<=asof)]
    if q.empty: return None
    row=q.sort_values(['period_end','available_date']).iloc[-1]
    if (asof-row.period_end).days>max_age: return None
    vals=row[['revenue','net_income','assets','liabilities']].astype(float)
    if not np.isfinite(vals).all() or vals.revenue<=0 or vals.assets<=0 or vals.liabilities<0: return None
    return row

def features(p,f,c):
    r=p.pct_change(fill_method=None); trend=p/p.rolling(c.trend_months).mean()-1
    mom=p/p.shift(c.momentum_months)-1; vol=r.rolling(c.vol_months).std()*np.sqrt(12)
    out=[]
    for d in p.index:
        for t in p.columns:
            x=latest_facts(f,t,d,c.max_age_days)
            margin=roa=lev=np.nan; avail=pd.NaT
            if x is not None:
                margin=x.net_income/x.revenue; roa=x.net_income/x.assets; lev=x.liabilities/x.assets; avail=x.available_date
            # Fixed, interpretable quality score; no cross-sectional or future fitting.
            quality=(float(np.clip(margin/.25,0,1)) + float(np.clip(roa/.15,0,1)) + float(np.clip((1-lev)/.5,0,1)))/3 if x is not None else np.nan
            technical=(.5*float(np.clip(mom.at[d,t]/.25,0,1))+.5*float(np.clip(trend.at[d,t]/.15,0,1)))
            out.append(dict(date=d,ticker=t,available_date=avail,margin=margin,roa=roa,liabilities_assets=lev,quality=quality,momentum=mom.at[d,t],trend=trend.at[d,t],vol=vol.at[d,t],technical=technical))
    return pd.DataFrame(out).set_index(['date','ticker'])

def target(s,c,dd):
    w=pd.Series(0.,index=s.index)
    if c.mode=='equal': return w+1/len(w)
    tech=(s.trend>0)&(s.momentum>0); fund=(s.margin>0)&(s.roa>0)&(s.liabilities_assets<.90)&(s.quality>=.35)
    if c.mode=='combined': eligible=tech&fund; score=.5*s.quality+.5*s.technical
    elif c.mode=='technical': eligible=tech; score=s.technical
    else: eligible=fund; score=s.quality
    eligible &= s.vol.notna() & (s.vol>0)
    z=(score[eligible]/s.vol[eligible]).clip(lower=0)
    if z.sum()<=0: return w
    # Cap without redistributing excess; remainder is cash. Conservative vol bound sum(w*sigma).
    w.loc[z.index]=(z/z.sum()).clip(upper=c.max_weight)
    bound=(w*s.vol.fillna(0)).sum()
    if bound>c.target_vol: w*=c.target_vol/bound
    if dd>=c.drawdown_trigger: w*=c.risk_multiplier
    return w

def rebalance(hold,cash,weights,rate):
    """Exact self-financing rebalance including fee on buys and sells; solve post-cost NAV."""
    nav=float(hold.sum()+cash); lo,hi=0.,nav
    for _ in range(60):
        mid=(lo+hi)/2; fee=rate*abs(weights*mid-hold).sum()
        if mid+fee>nav: hi=mid
        else: lo=mid
    post=(lo+hi)/2; new=weights*post; trades=new-hold; fee=float(rate*abs(trades).sum()); cash_new=post-float(new.sum())
    if abs(nav-post-fee)>1e-7*nav or cash_new < -1e-7: raise ArithmeticError('cash conservation failure')
    return new,max(0.,cash_new),trades,fee

def run(p,f,b,c,start,end,liquidate=True):
    validate(p,f,b); feat=features(p,f,c); dates=p.loc[start:end].index
    if len(dates)<2 or dates[0]==p.index[0]: raise ValueError('need prior signal month and two evaluation endpoints')
    if not dates[1:].isin(b.index).all(): raise ValueError('benchmark missing evaluation months')
    hold=pd.Series(0.,index=p.columns); cash=c.initial; peak=c.initial; bench=c.initial; prev=None; log=[]; orders=[]; rate=c.cost_bps/10000
    for j,d in enumerate(dates):
        if prev is not None: hold*=p.loc[d]/p.loc[prev]; bench*=1+float(b.loc[d])
        before=float(hold.sum()+cash); peak=max(peak,before); dd=1-before/peak
        sig=p.index[p.index.get_loc(d)-1]
        # Risk overlay uses only prior execution's observed drawdown, not today's unknown close.
        prior_dd=log[-1]['drawdown'] if log else 0.
        w=target(feat.loc[sig],c,prior_dd)
        if j==len(dates)-1 and liquidate: w[:]=0.
        elif j==len(dates)-1: w=hold/before
        hold,cash,trades,fee=rebalance(hold,cash,w,rate)
        for t in p.columns:
            if abs(trades[t])>1e-8: orders.append(dict(date=d,signal_date=sig,ticker=t,trade_value=trades[t],fee=abs(trades[t])*rate,target_weight=w[t],available_date=feat.loc[(sig,t),'available_date']))
        nav=float(hold.sum()+cash); peak=max(peak,nav)
        # Benchmark charged entry and exit at identical one-way cost; index itself is not tradable.
        if j==0 or (j==len(dates)-1 and liquidate): bench*=1/(1+rate) if j==0 else 1-rate
        log.append(dict(date=d,signal_date=sig,nav=nav,benchmark=bench,cash=cash,fee=fee,turnover=float(abs(trades).sum()/before),drawdown=1-nav/peak,exposure=float(hold.sum()/nav),**{f'w_{t}':hold[t]/nav for t in p.columns}))
        prev=d
    return pd.DataFrame(log).set_index('date'),pd.DataFrame(orders),feat

def metrics(values,initial):
    v=np.asarray(values,float); n=len(v)-1
    if n<1: raise ValueError('not enough periods')
    # Entry fee included in first monthly return; no extra artificial month.
    r=v[1:]/np.r_[initial,v[1:-1]]-1
    peak=np.maximum.accumulate(np.r_[initial,v]); dd=1-np.r_[initial,v]/peak
    sd=np.std(r,ddof=1) if n>1 else np.nan
    return dict(total_return=v[-1]/initial-1,cagr=(v[-1]/initial)**(12/n)-1,volatility=sd*np.sqrt(12),sharpe_zero_rf=np.mean(r)/sd*np.sqrt(12) if sd>0 else None,max_drawdown=float(dd.max()),ending_nav=float(v[-1]),months=n)
