import unittest
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal,assert_series_equal
from engine import Config,features,latest_facts,target,rebalance,run,metrics,validate
from main import load
from sources import parse_sec

class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.p,cls.f,cls.b=load(Path(__file__).parent/'data');cls.c=Config()
    def test_snapshot_validation(self): validate(self.p,self.f,self.b)
    def test_missing_prices_rejected(self):
        p=self.p.copy();p.iloc[0,0]=np.nan
        with self.assertRaises(ValueError): validate(p,self.f,self.b)
    def test_missing_month_rejected(self):
        with self.assertRaises(ValueError): validate(self.p.drop(self.p.index[4]),self.f,self.b)
    def test_duplicate_filing_rejected(self):
        with self.assertRaises(ValueError): validate(self.p,pd.concat([self.f,self.f.iloc[:1]]),self.b)
    def test_filing_date_strict(self):
        f=self.f.iloc[[0]];d=f.available_date.iloc[0];t=f.ticker.iloc[0]
        self.assertIsNone(latest_facts(f,t,d,460)); self.assertIsNotNone(latest_facts(f,t,d+pd.Timedelta(days=1),460))
    def test_stale_rejected(self):
        f=self.f.iloc[[0]];self.assertIsNone(latest_facts(f,f.ticker.iloc[0],f.period_end.iloc[0]+pd.Timedelta(days=461),460))
    def test_future_filing_perturbation(self):
        cut=pd.Timestamp('2020-06-30');a=features(self.p,self.f,self.c).loc[:cut]; f=self.f.copy();f.loc[f.available_date>=cut,'net_income']*=100
        assert_frame_equal(a,features(self.p,f,self.c).loc[:cut])
    def test_future_price_perturbation(self):
        cut=pd.Timestamp('2020-06-30');p=self.p.copy();p.loc[p.index>cut]*=100
        assert_frame_equal(features(self.p,self.f,self.c).loc[:cut],features(p,self.f,self.c).loc[:cut])
    def test_prefix_invariance(self):
        cut='2020-06-30';a,_,_=run(self.p,self.f,self.b,self.c,'2017-12-31','2022-05-31');b,_,_=run(self.p.loc[:cut],self.f,self.b,self.c,'2017-12-31',cut)
        assert_frame_equal(a.loc[:cut].iloc[:-1],b.iloc[:-1])
    def test_signal_lag_and_facts(self):
        a,o,_=run(self.p,self.f,self.b,self.c,'2017-12-31','2022-05-31');self.assertTrue((a.signal_date<a.index).all());self.assertTrue((o.available_date.dropna()<o.loc[o.available_date.notna(),'signal_date']).all());self.assertTrue((o.signal_date<o.date).all())
    def test_execution_close_unknown_to_weights(self):
        d=pd.Timestamp('2020-06-30');p=self.p.copy();p.loc[d,'AAPL']*=2
        a,_,_=run(self.p,self.f,self.b,self.c,'2017-12-31','2022-05-31');b,_,_=run(p,self.f,self.b,self.c,'2017-12-31','2022-05-31')
        np.testing.assert_allclose(a.loc[d,['w_AAPL','w_MSFT']].astype(float),b.loc[d,['w_AAPL','w_MSFT']].astype(float))
    def test_risk_constraints(self):
        for d,s in features(self.p,self.f,self.c).groupby(level=0):
            s=s.droplevel(0);w=target(s,self.c,0);self.assertTrue((w>=0).all());self.assertLessEqual(w.max(),.4+1e-12);self.assertLessEqual(w.sum(),1+1e-12);self.assertLessEqual((w*s.vol.fillna(0)).sum(),.15+1e-12);assert_series_equal(target(s,self.c,.16),w*.5)
    def test_rebalance_fee_conservation(self):
        h=pd.Series([0.,0.]);w=pd.Series([.4,.4]);n,c,t,f=rebalance(h,10000,w,.002);self.assertAlmostEqual(n.sum()+c+f,10000);self.assertAlmostEqual(f,abs(t).sum()*.002);self.assertAlmostEqual((n.sum()+c),10000/(1+.8*.002)); self.assertGreaterEqual(c,0)
        n2,c2,t2,f2=rebalance(n,c,w*0,.002);self.assertAlmostEqual(n2.sum(),0);self.assertAlmostEqual(c2,n.sum()+c-f2)
    def test_flat_portfolio_and_benchmark_fees(self):
        p=self.p.copy()*0+100;b=self.b.copy()*0; a,_,_=run(p,self.f,b,self.c,'2017-12-31','2022-05-31');self.assertTrue((a.nav==10000).all());self.assertAlmostEqual(a.benchmark.iloc[-1],10000/(1+.002)*(1-.002))
    def test_total_fee_matches_order_ledger(self):
        a,o,_=run(self.p,self.f,self.b,self.c,'2017-12-31','2022-05-31');self.assertAlmostEqual(a.fee.sum(),o.fee.sum());self.assertAlmostEqual(a.exposure.iloc[-1],0);self.assertTrue((a.cash>=0).all())
    def test_metrics_known_return(self):
        m=metrics([100,110,90,120],100);self.assertAlmostEqual(m['total_return'],.2);self.assertAlmostEqual(m['max_drawdown'],1-90/110)
    def test_sec_parser_accession_and_future_revision(self):
        def row(val,acc,filed,annual=False):
            return dict(end='2020-12-31',filed=filed,accn=acc,form='10-K',val=val,**({'start':'2020-01-01'} if annual else {}))
        tags={}
        for tag,v,annual in [('Revenues',100,True),('NetIncomeLoss',20,True),('Assets',200,False),('Liabilities',80,False)]:
            tags[tag]={'units':{'USD':[row(v,'a','2021-02-01',annual),row(v*2,'b','2021-03-01',annual)]}}
        f=parse_sec({'facts':{'us-gaap':tags}},'X',1);self.assertEqual(len(f),2); self.assertEqual(latest_facts(f,'X',pd.Timestamp('2021-02-15'),460).revenue,100);self.assertEqual(latest_facts(f,'X',pd.Timestamp('2021-03-15'),460).revenue,200)
    def test_benchmark_missing_rejected(self):
        with self.assertRaises(ValueError): run(self.p,self.f,self.b.drop(pd.Timestamp('2020-06-30')),self.c,'2017-12-31','2022-05-31')
if __name__=='__main__': unittest.main(verbosity=2)
