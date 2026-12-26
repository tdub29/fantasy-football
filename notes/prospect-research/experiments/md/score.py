"""MD1 scoring per CHARTER.md. One run."""
import sys,pathlib,json,numpy as np,pandas as pd,warnings; warnings.filterwarnings("ignore")
H=pathlib.Path(__file__).resolve().parent; S=H.parent; sys.path[:0]=[str(S/"idpv8/projections"),str(S/"idpv8/notes/prospect-research/experiments")]
import os; os.environ["N_DATA"]=os.environ["FF"]+"/projections/nflverse-cache"
import build_prospect_model as bpm, n_common as nc
from sklearn.isotonic import IsotonicRegression
R=pd.read_csv(H/"rows.csv"); T=bpm.TARGET
A=pd.read_csv(nc.EXP/"M4-oof.csv"); A=A[[T[p][0]==c for p,c in zip(A.pos,A.cut)]]
sea=nc.seasons(); y4=A.drop_duplicates(["gsis_id","pos"]).set_index(["gsis_id","pos"]).y
ros=pd.concat([pd.read_parquet(nc.DATA/f"roster_{y}.parquet",columns=["gsis_id","full_name","season","position"]) for y in range(2014,2026)]); ros["nn"]=ros.full_name.fillna("").map(lambda s:__import__("bmc").norm_name(s))
def lab(r):
    cut,win=T[r.pos]; d=r.dcls if r.dcls==r.dcls else r.cls
    if d+win-1>2025: return np.nan,"open"
    if (r.gsis,r.pos) in y4.index: return float(y4[(r.gsis,r.pos)]),"oof"
    g=[r.gsis] if isinstance(r.gsis,str) and r.gsis else list(ros[(ros.nn==r.nn)&ros.season.between(d,d+2)&ros.position.isin(["QB","RB","WR","TE"])].gsis_id.dropna().unique())
    if not g: return 0.,"never on a roster" if r.how=="none" else "drafted, no id"
    m=sea[sea.player_id.isin(g)&sea.season.between(d,d+win-1)]
    for q in m.itertuples():
        pool=sea[(sea.season==q.season)&(sea.spos==r.pos)].ppg
        if 1+(pool>q.ppg).sum()<=cut: return 1.,"rebuilt"
    return 0.,"rebuilt"
z=[lab(r) for r in R.itertuples()]; R["y"]=[a for a,_ in z]; R["lsrc"]=[b for _,b in z]
print(R.lsrc.value_counts().to_dict()); print("rebuilt hits / undrafted hits",R[(R.y==1)&(R.lsrc!="oof")][["cls","name","pos","pick"]].values.tolist())
def k0(pos,classes):
    a=A[(A.pos==pos)&A["class"].isin(classes)]; m=bpm.fit_baseline(np.log(a[["pick"]].to_numpy(float)),a.y.to_numpy(float),None)
    return lambda pk: m.predict_proba(np.log(np.asarray(pk,float)).reshape(-1,1))[:,1]
GR=np.arange(1,263.)
def md1(f,tr):
    v=np.where(tr.pick.notna(),f(tr.pick.fillna(262).clip(upper=262)),0.); lm=np.log(tr.mock.to_numpy(float))
    W=np.exp(-.5*((np.log(GR)[:,None]-lm)/.35)**2); g=(W@v)/np.maximum(W.sum(1),1e-12)
    last=GR<=tr.mock.max(); iso=IsotonicRegression(increasing=False,out_of_bounds="clip").fit(GR[last],g[last],sample_weight=W.sum(1)[last]); return lambda pk: iso.predict(np.asarray(pk,float))
lg=lambda p:np.log(np.clip(p,1e-4,1-1e-4)/(1-np.clip(p,1e-4,1-1e-4)))
from sklearn.linear_model import LogisticRegression
def run(mode):
    o=[]
    for c in sorted(R.cls.unique()):
        te=R[(R.cls==c)&R.y.notna()]; M=R[R.cls<c] if mode=="fwd" else R[(R.cls!=c)&(R.cls<=2025)]
        if te.empty or M.cls.nunique()<3: continue
        fr=[]
        for pos,(cut,win) in T.items():
            cl=[k for k in A["class"].unique() if (k<=c-win if mode=="fwd" else k!=c)]; f=k0(pos,cl); q=te[te.pos==pos].copy()
            if len(q): q["served"]=f(q.mock); q["md1"]=md1(f,M)(q.mock); q["oracle"]=np.where(q.pick.notna(),f(q.pick.fillna(262).clip(upper=262)),0.001); o.append(q)
            t=M[(M.pos==pos)&M.y.notna()&((M.cls+win<=c) if mode=="fwd" else True)].copy(); t["s"]=f(t.mock) if len(t) else []; fr.append(t)
        t=pd.concat(fr)
        if t.y.sum()>=5:
            m=LogisticRegression(C=1e4).fit(lg(t.s.to_numpy(float))[:,None],t.y)
            for q in o:
                if (q.cls==c).all(): q["fit2"]=m.predict_proba(lg(q.served.to_numpy())[:,None])[:,1]
    return pd.concat(o,ignore_index=True)
res={}
for mode in("fwd","loco"):
    q=run(mode); q.to_csv(H/f"oof_{mode}.csv",index=False); L={a:nc.nll(q.y,q[a]) for a in("served","md1","oracle")}; d=(L["served"]-L["md1"]).to_numpy(); g=q.cls.to_numpy(); C=np.unique(g); rng=np.random.default_rng(7)
    s=np.array([d[g==c].sum() for c in C]); n=np.array([(g==c).sum() for c in C]); I=rng.integers(0,len(C),(4000,len(C))); b=s[I].sum(1)/n[I].sum(1)
    k=q.fit2.notna() if "fit2" in q else None
    print(f"\n{mode}: n {len(q)} hits {int(q.y.sum())} classes {C.min()}-{C.max()} | log loss "+" ".join(f"{a} {v.mean():.4f}" for a,v in L.items())+f" | win {np.mean(b>0):.1%} 90% [{np.quantile(b,.05):.4f},{np.quantile(b,.95):.4f}] | forecast hits served {q.served.sum():.1f} md1 {q.md1.sum():.1f}"+(f" | fit2 rows {k.sum()}: served {nc.nll(q.y[k],q.served[k]).mean():.4f} md1 {nc.nll(q.y[k],q.md1[k]).mean():.4f} fit2 {nc.nll(q.y[k],q.fit2[k]).mean():.4f}" if k is not None else ""))
    print(q.assign(ls=L["served"],lm=L["md1"]).groupby("pos").agg(n=("y","size"),hits=("y","sum"),served=("served","sum"),md1=("md1","sum"),ls=("ls","mean"),lm=("lm","mean")).round(3).to_string())
    print(q.assign(band=pd.cut(q.mock,[0,16,32,64,140])).groupby("band").agg(n=("y","size"),hit=("y","mean"),served=("served","mean"),md1=("md1","mean")).round(3).to_string())
    print("by class gain",{int(c):round(float(d[g==c].mean()),3) for c in C})
x=R[(R.cls<=2025)]; x=x.assign(band=pd.cut(x.mock,[0,16,32,64,140])); u=x.pick.fillna(262)
print("\nmock vs real pick, all positions 2014-2025"); print(x.assign(p=u,r1=u<=32,late=(u>100),und=x.pick.isna(),back=x.dcls>x.cls).groupby("band").agg(n=("p","size"),mock=("mock","median"),real=("p","median"),round1=("r1","mean"),after100=("late","mean"),undrafted=("und","mean"),nextyear=("back","mean")).round(2).to_string())
