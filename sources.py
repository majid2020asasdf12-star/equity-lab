"""Optional online adapters. Requires network and a Tiingo token; no credentials stored."""
import os, time, json
from pathlib import Path
import requests
import pandas as pd
import numpy as np

REVENUE=('RevenueFromContractWithCustomerExcludingAssessedTax','SalesRevenueNet','Revenues')
FIELDS={'revenue':REVENUE,'net_income':('NetIncomeLoss','ProfitLoss'),'assets':('Assets',),'liabilities':('Liabilities',)}

def get_json(url,headers,params=None):
    for n in range(3):
        r=requests.get(url,headers=headers,params=params,timeout=45)
        if r.status_code in (429,500,502,503,504):
            time.sleep(2**n); continue
        r.raise_for_status(); return r.json()
    raise RuntimeError(f'provider failed: {url}')

def parse_sec(blob,ticker,cik):
    """Use same accession, exact annual period and filing date; never use latest restated history wholesale."""
    facts=blob['facts']['us-gaap']; reports={}
    for field,tags in FIELDS.items():
        for priority,tag in enumerate(tags):
            for x in facts.get(tag,{}).get('units',{}).get('USD',[]):
                if x.get('form') not in ('10-K','10-K/A') or not all(k in x for k in ('end','filed','accn','val')): continue
                end,filed=pd.Timestamp(x['end']),pd.Timestamp(x['filed'])
                if not 0<=(filed-end).days<=180: continue
                if field in ('revenue','net_income') and ('start' not in x or not 330<=(end-pd.Timestamp(x['start'])).days<=400): continue
                if field in ('assets','liabilities') and 'start' in x: continue
                key=(x['accn'],end,filed); d=reports.setdefault(key,{})
                old=d.get(field)
                if old is None or priority<old[0]: d[field]=(priority,x['val'])
                elif priority==old[0] and old[1]!=x['val']: d[field]=(priority,np.nan) # ambiguous fact fails closed
    rows=[]
    for (acc,end,filed),d in reports.items():
        # Keep incomplete annual filings if identified by an annual income item, to avoid silent stale fallback.
        if not ('revenue' in d or 'net_income' in d): continue
        rows.append(dict(ticker=ticker,period_end=end,available_date=filed,source=f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-","")}/',**{k:d.get(k,(0,np.nan))[1] for k in FIELDS}))
    out=pd.DataFrame(rows)
    if out.empty: raise ValueError(f'No annual facts: {ticker}')
    if out.duplicated(['ticker','period_end','available_date']).any(): raise ValueError(f'ambiguous same-day filings: {ticker}')
    return out

def download(tickers,start,end,dest):
    token=os.environ.get('TIINGO_TOKEN'); ua=os.environ.get('SEC_USER_AGENT')
    if not token or not ua or '@' not in ua: raise ValueError('Set TIINGO_TOKEN and SEC_USER_AGENT (name + contact email)')
    if 'SPY' in tickers: raise ValueError('SPY reserved for benchmark')
    # Require complete months, reject current month.
    start=pd.Timestamp(start); end=pd.Timestamp(end)
    if start.day!=1 or end!=end+pd.offsets.MonthEnd(0) or end>=pd.Timestamp.now().normalize().replace(day=1): raise ValueError('Use complete calendar months only')
    dest=Path(dest); dest.mkdir(parents=True,exist_ok=True); raw=dest/'raw'; raw.mkdir(exist_ok=True)
    mapping=get_json('https://www.sec.gov/files/company_tickers.json',{'User-Agent':ua}); (raw/'sec_tickers.json').write_text(json.dumps(mapping))
    ciks={v['ticker']:v['cik_str'] for v in mapping.values()}; series={}; fundamental=[]; dates={}
    for t in [*tickers,'SPY']:
        url=f'https://api.tiingo.com/tiingo/daily/{t.lower()}/prices'
        data=get_json(url,{'Authorization':f'Token {token}'},{'startDate':str(start.date()),'endDate':str(end.date()),'format':'json'})
        (raw/f'{t}_prices.json').write_text(json.dumps(data)); p=pd.DataFrame(data)
        if p.empty: raise ValueError(f'No prices: {t}')
        p['date']=pd.to_datetime(p.date,utc=True).dt.tz_localize(None).dt.normalize(); p=p.set_index('date').sort_index()
        if p.index.has_duplicates or not np.isfinite(p.adjClose).all() or (p.adjClose<=0).any(): raise ValueError(f'Invalid daily prices: {t}')
        dates[t]=p.index; series[t]=p.adjClose.groupby(p.index.to_period('M')).last()
        if t=='SPY': continue
        if t not in ciks: raise ValueError(f'CIK unavailable: {t}')
        time.sleep(.2); cik=ciks[t]; blob=get_json(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json',{'User-Agent':ua}); (raw/f'{t}_sec.json').write_text(json.dumps(blob)); fundamental.append(parse_sec(blob,t,cik))
    # Fail on nonmatching sessions; no forward fill or survivorship masking.
    for t in tickers:
        if not dates[t].equals(dates['SPY']): raise ValueError(f'Session mismatch {t} vs SPY')
    p=pd.DataFrame(series); p.index=p.index.to_timestamp('M'); p.index.name='date'
    if not p.index.to_period('M').equals(pd.period_range(start,end,freq='M')) or p.isna().any().any(): raise ValueError('Incomplete monthly history')
    p.drop(columns='SPY').to_csv(dest/'prices.csv'); p.SPY.pct_change(fill_method=None).dropna().rename('benchmark_return').to_csv(dest/'benchmark.csv'); pd.concat(fundamental).to_csv(dest/'fundamentals.csv',index=False)
