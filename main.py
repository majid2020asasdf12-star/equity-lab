from pathlib import Path
import argparse, json, hashlib
from dataclasses import asdict, replace
import pandas as pd
from engine import Config, run, metrics
ROOT=Path(__file__).parent

def load(folder):
    p=pd.read_csv(folder/'prices.csv',index_col='date',parse_dates=['date']).drop(columns=['SP500_PRICE'],errors='ignore')
    f=pd.read_csv(folder/'fundamentals.csv',parse_dates=['period_end','available_date']); b=pd.read_csv(folder/'benchmark.csv',index_col='date',parse_dates=['date']).benchmark_return
    return p,f,b

def backtest(folder,out,start,end,cost):
    p,f,b=load(folder); out.mkdir(parents=True,exist_ok=True); c=Config(cost_bps=cost)
    summary={}; curves={}
    for mode in ('combined','technical','fundamental','equal'):
        cc=replace(c,mode=mode); log,orders,feat=run(p,f,b,cc,start,end); summary[mode]=metrics(log.nav,c.initial)|{'fees_usd':float(log.fee.sum()),'turnover_sum':float(log.turnover.sum()),'trades':len(orders),'average_exposure':float(log.exposure.iloc[:-1].mean())};curves[mode]=log.nav
        if mode=='combined':
            log.to_csv(out/'monthly_nav.csv');orders.to_csv(out/'trades.csv',index=False);feat.loc[:end].to_csv(out/'features.csv'); summary['benchmark']=metrics(log.benchmark,c.initial);curves['benchmark']=log.benchmark
    sens={}
    for bp in (0,10,20,50,100):
        log,_,_=run(p,f,b,replace(c,cost_bps=bp),start,end);sens[str(bp)]=metrics(log.nav,c.initial)|{'fees_usd':float(log.fee.sum())}
    result={'start':str(log.index[0].date()),'end':str(log.index[-1].date()),'config':asdict(c),'metrics':summary,'cost_sensitivity':sens,'data_hashes':{x:hashlib.sha256((folder/x).read_bytes()).hexdigest() for x in ('prices.csv','fundamentals.csv','benchmark.csv')}}
    (out/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False)); pd.DataFrame(summary).T.to_csv(out/'metrics.csv');pd.DataFrame(sens).T.to_csv(out/'cost_sensitivity.csv'); pd.DataFrame(curves).to_csv(out/'comparison.csv')
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(10,5)); frame=pd.DataFrame(curves); frame[['combined','benchmark','equal']].plot(ax=ax);ax.set(title='Monthly portfolio NAV (net of modeled costs)',ylabel='USD',xlabel='Month end');ax.grid(alpha=.2);fig.tight_layout();fig.savefig(out/'equity_curve.png',dpi=150);plt.close(fig)
    return result

def main():
    parser=argparse.ArgumentParser(); sub=parser.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('backtest');b.add_argument('--data',type=Path,default=ROOT/'data');b.add_argument('--out',type=Path,default=ROOT/'results'/'full');b.add_argument('--start',default='2017-12-31');b.add_argument('--end',default='2022-05-31');b.add_argument('--cost-bps',type=float,default=20)
    d=sub.add_parser('download');d.add_argument('--tickers',nargs='+',required=True);d.add_argument('--start',required=True);d.add_argument('--end',required=True);d.add_argument('--out',type=Path,required=True)
    a=sub.add_parser('analyze');a.add_argument('--data',type=Path,default=ROOT/'data');a.add_argument('--asof',required=True)
    args=parser.parse_args()
    if args.cmd=='download':
        from sources import download;download([t.upper() for t in args.tickers],args.start,args.end,args.out)
    elif args.cmd=='backtest': print(json.dumps(backtest(args.data,args.out,args.start,args.end,args.cost_bps)['metrics'],indent=2))
    else:
        from engine import features,target,validate
        p,f,b=load(args.data);validate(p,f,b);d=pd.Timestamp(args.asof);p=p.loc[:d];s=features(p,f,Config()).loc[p.index[-1]].copy();s['target_weight_before_drawdown_overlay']=target(s,Config(),0); print('Signal month:',p.index[-1].date(),' / execute no earlier than next month-end');print(s.to_string())
if __name__=='__main__':main()
