"""MD2 per CHARTER2.md. One run."""
import sys,pathlib,numpy as np,pandas as pd,warnings; warnings.filterwarnings("ignore")
H=pathlib.Path(__file__).resolve().parent; S=H.parent; sys.path[:0]=[str(S/"idpv8/projections"),str(S/"idpv8/notes/prospect-research/experiments")]
import build_prospect_model as bpm, contextlib, io
from sklearn.linear_model import LogisticRegression
EXP=S/"idpv8/notes/prospect-research/experiments"; T=bpm.TARGET; M7={"QB":"F2","RB":"F2","WR":"F3","TE":"F1"}
A=pd.read_csv(EXP/"M4-oof.csv"); A=A[[T[p][0]==c for p,c in zip(A.pos,A.cut)]].reset_index(drop=True)
m=pd.read_csv(EXP/"M7-oof.csv"); A["m7"]=[{(p,g):v for p in M7 for g,v in zip(m[m.pos==p].gsis_id,m[m.pos==p][f"p_{M7[p]}"])}.get((p,g),np.nan) for p,g in ()] if 0 else np.nan
for p,f in M7.items(): k=A.pos==p; A.loc[k,"m7"]=A.gsis_id[k].map(m[m.pos==p].set_index("gsis_id")[f"p_{f}"])
R=pd.read_csv(H/"rows.csv"); R=R[R.dcls==R.cls].drop_duplicates(["cls","gsis"]); mk={(c,g):v for c,g,v in zip(R.cls,R.gsis,R.mock)}
sys.argv=["x"]; b=io.StringIO()
with contextlib.redirect_stdout(b): import join
DEP={}
for (s,c),d in join.D.items(): DEP[c]=max(DEP.get(c,0),d)
c0=A["class"].to_numpy(int); pk=A.pick.to_numpy(float); y=A.y.to_numpy(float); pos=A.pos.to_numpy()
mo=np.array([mk.get((c,g),max(p,DEP[c]+1) if c in DEP else np.nan) for c,g,p in zip(c0,A.gsis_id,pk)]); A["mock"]=mo; A["listed"]=[(c,g) in mk for c,g in zip(c0,A.gsis_id)]
win=np.array([T[p][1] for p in pos]); LP=np.log(pk); LM=np.log(mo); W=np.round(np.arange(0,.71,.1),1)
nll=lambda y,p:-(y*np.log(np.clip(p,1e-4,1-1e-4))+(1-y)*np.log(1-np.clip(p,1e-4,1-1e-4))); lg=lambda p:np.log(np.clip(p,1e-4,1-1e-4)/(1-np.clip(p,1e-4,1-1e-4))); sg=lambda z:1/(1+np.exp(-z))
fits={}
def k0(p,tr):
    key=(p,tr.tobytes())
    if key not in fits: k=tr&(pos==p); fits[key]=bpm.fit_baseline(LP[k][:,None],y[k],None)
    return lambda x:fits[key].predict_proba(np.asarray(x)[:,None])[:,1]
def choose(tr):
    """tr: rows usable for training. Inner: each mock class read by a K0 fitted without it."""
    L=np.zeros(len(W)); n=0
    for c in np.unique(c0[tr&~np.isnan(mo)]):
        for p in T:
            q=tr&(c0==c)&(pos==p); r=tr&(c0!=c)
            if q.any():
                f=k0(p,r); n+=q.sum()
                for i,w in enumerate(W): L[i]+=nll(y[q],f((1-w)*LP[q]+w*LM[q])).sum()
    return (W[int(np.argmin(np.round(L/n,9)))],n) if n else (None,0)
def run(mode):
    out=[];ws={}
    for c in range(2018 if mode=="fwd" else 2014,2024):
        for p in T:
            te=(c0==c)&(pos==p)
            if not te.any(): continue
            tr=(c0<=c-win) if mode=="fwd" else (c0!=c)
            w,n=choose(tr)
            if w is None or n<30: continue
            f=k0(p,(c0<=c-T[p][1]) if mode=="fwd" else (c0!=c)); ws[c]=float(w)
            q=A[te][["pos","class","name","pick","mock","listed","y","m7"]].copy(); q["k0"]=f(LP[te]); q["md2"]=f((1-w)*LP[te]+w*LM[te]); q["w"]=w; out.append(q)
    q=pd.concat(out,ignore_index=True); q["m7md2"]=sg(lg(q.m7)+lg(q.md2)-lg(q.k0)); q.to_csv(H/f"md2_{mode}.csv",index=False); print("w by class",ws); return q
def cmp(q,a,b):
    d=(nll(q.y,q[a])-nll(q.y,q[b])).to_numpy(); g=q["class"].to_numpy(); C=np.unique(g); I=np.random.default_rng(7).integers(0,len(C),(4000,len(C))); s=np.array([d[g==c].sum() for c in C]); n=np.array([(g==c).sum() for c in C]); B=s[I].sum(1)/n[I].sum(1); r=g>=2020
    print(f"  {b} vs {a}: {nll(q.y,q[a]).mean():.4f} -> {nll(q.y,q[b]).mean():.4f} gain {d.mean():+.4f} win {np.mean(B>0):.1%} [{np.quantile(B,.05):+.4f},{np.quantile(B,.95):+.4f}] 2020on {d[r].mean():+.4f} by class",{int(c):round(float(d[g==c].mean()),4) for c in C},"by pos",{p:round(float(d[(q.pos==p).to_numpy()].mean()),4) for p in T})
for mode in("fwd","loco"):
    q=run(mode); print(mode,"n",len(q),"hits",int(q.y.sum()),"m7 missing",q.m7.isna().sum()); cmp(q,"k0","md2")
    if mode=="fwd":
        q=q[q.m7.notna()]; cmp(q,"m7","m7md2")
        for a in("k0","md2","m7","m7md2"): l=LogisticRegression(C=1e6).fit(lg(q[a]).to_numpy()[:,None],q.y); print("  slope",a,round(l.coef_[0,0],2),"sum",round(q[a].sum(),1))
    g=np.where(~q.listed,"not mocked",np.where(q.pick>1.5*q.mock,"slid 1.5x+",np.where(q.pick<q.mock/1.5,"rose 1.5x+","near mock"))); print(q.assign(g=g).groupby("g").agg(n=("y","size"),hits=("y","sum"),k0=("k0","sum"),md2=("md2","sum"),m7=("m7","sum")).round(1).to_string())
