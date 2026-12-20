"""Rebuild the offline snapshot from the Matplotlib sample and transcribed public facts."""
from pathlib import Path
import pandas as pd
from matplotlib.cbook import get_sample_data
D=Path(__file__).parent/'data'; D.mkdir(exist_ok=True)
p=pd.read_csv(get_sample_data('Stocks.csv',asfileobj=False),comment='#',parse_dates=['Date']).set_index('Date')
p=p.loc['2016-01-01':'2022-05-01',['AAPL','MSFT','^GSPC']].dropna(); p.index=p.index.to_period('M').to_timestamp('M'); p.index.name='date'; p.rename(columns={'^GSPC':'SP500_PRICE'}).to_csv(D/'prices.csv')
a=[(2017,'09-30',229234,48351,375319,241272,'000032019317000070/a10-k20179302017.htm'),(2018,'09-29',265595,59531,365725,258578,'000032019318000145/a10-k20189292018.htm'),(2019,'09-28',260174,55256,338516,248028,'000032019319000119/a10-k20199282019.htm'),(2020,'09-26',274515,57411,323888,258549,'000032019320000096/aapl-20200926.htm'),(2021,'09-25',365817,94680,351002,287912,'000032019321000105/aapl-20210925.htm')]
m=[(2017,'06-30',89950,21204,241086,168692,'000156459017014900/msft-10k_20170630.htm'),(2018,'06-30',110360,16571,258848,176130,'000156459018019062/msft-10k_20180630.htm'),(2019,'06-30',125843,39240,286556,184226,'000156459019027952/msft-10k_20190630.htm'),(2020,'06-30',143015,44281,301311,183007,'000156459020034944/msft-10k_20200630.htm'),(2021,'06-30',168088,61271,333779,191791,'000156459021039151/msft-10k_20210630.htm')]
rows=[]
for ticker,cik,lag,items in [('AAPL',320193,'11-30',a),('MSFT',789019,'08-31',m)]:
 for y,end,rev,ni,assets,liab,path in items:
  rows.append([ticker,f'{y}-{end}',f'{y}-{lag}',rev*1e6,ni*1e6,assets*1e6,liab*1e6,f'https://www.sec.gov/Archives/edgar/data/{cik}/{path}'])
pd.DataFrame(rows,columns='ticker period_end available_date revenue net_income assets liabilities source'.split()).to_csv(D/'fundamentals.csv',index=False)
b={2017:[1.90,3.97,.12,1.03,1.41,.62,2.06,.31,2.06,2.33,3.07,1.11],2018:[5.72,-3.69,-2.54,.38,2.41,.62,3.72,3.26,.57,-6.84,2.04,-9.03],2019:[8.01,3.21,1.94,4.05,-6.35,7.05,1.44,-1.58,1.87,2.17,3.63,3.02],2020:[-.04,-8.23,-12.35,12.82,4.76,1.99,5.64,7.19,-3.80,-2.66,10.95,3.84],2021:[-1.01,2.76,4.38,5.34,.70,2.33,2.38,3.04,-4.65,7.01,-.69,4.48],2022:[-5.17,-2.99,3.71,-8.72,.18]}
r=pd.Series({pd.Timestamp(y,i+1,1)+pd.offsets.MonthEnd(0):v/100 for y,vals in b.items() for i,v in enumerate(vals)},name='benchmark_return');r.index.name='date';r.to_csv(D/'benchmark.csv')
