import h5py, pandas as pd, numpy as np, glob, json
from sklearn.preprocessing import PolynomialFeatures
from sklearn.linear_model import LinearRegression
import os
D=os.environ.get('WITNESS_SRBENCH', 'data/llm-srbench')  # local LLM-SRBench download
f=h5py.File(D+'/lsr_bench_data.hdf5','r')
nm=lambda y,p: float(np.mean((y-p)**2)/np.var(y))
picked={}
for dom,pq in (('bio_pop_growth','lsr_synth_bio_pop_growth'),('chem_react','lsr_synth_chem_react'),('matsci','lsr_synth_matsci'),('phys_osc','lsr_synth_phys_osc')):
    meta=pd.read_parquet(glob.glob(f'{D}/data/{pq}-*.parquet')[0]).set_index('name')
    names=sorted(meta.index, key=lambda s:int(''.join(c for c in s if c.isdigit())))
    rows=[]
    for name in names:
        g=f['lsr_synth'][dom][name]
        tr,te,oo=[np.asarray(g[k],float) for k in ('train','test','ood_test')]
        props=list(meta.loc[name,'symbol_properties']); syms=list(meta.loc[name,'symbols'])
        oi=props.index('O'); vi=[i for i,p in enumerate(props) if p=='V']
        X,y=tr[:,vi],tr[:,oi]
        lin=LinearRegression().fit(X,y); r_lin=nm(y,lin.predict(X))
        pf=PolynomialFeatures(3); m=LinearRegression().fit(pf.fit_transform(X),y)
        p_id=nm(te[:,oi],m.predict(pf.transform(te[:,vi]))); p_ood=nm(oo[:,oi],m.predict(pf.transform(oo[:,vi])))
        ok = r_lin>0.05 and p_ood>10*p_id
        rows.append((name,len(vi),round(r_lin,3),f'{p_id:.1e}',f'{p_ood:.1e}',ok))
        if ok and dom not in picked: picked[dom]=dict(name=name,inputs=[syms[i] for i in vi],output=syms[oi],expression=meta.loc[name,'expression'],descs=list(meta.loc[name,'symbol_descs']),symbols=syms)
    print(dom,'first 8:',rows[:8])
print(json.dumps(picked,indent=1)[:3000])
