"""Mock picks -> actual picks -> hit labels. Writes rows.csv. Prints match problems only, no accuracy."""
import sys,re,sqlite3,collections,pathlib,pandas as pd,numpy as np
H=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(H)); import parse as P, bmc
FF=pathlib.Path(__import__("os").environ["FF"])  # main checkout: holds the DB and nflverse cache
OFF={None:1,1:17,2:33,3:65,4:97}
ALIAS={"HB":"RB","TB":"RB","WR/RB":"WR","RB/WR":"RB","TE/WR":"TE","WR/TE":"WR","CB/WR":"X"}
nn=bmc.norm_name; NICK0={'emmanuel hall':'emanuel hall'}
src=collections.defaultdict(lambda:collections.defaultdict(dict)); cov=collections.defaultdict(set)
for f in sorted(P.R.glob("*.html")):
    s,c,*k=f.stem.split("_"); c=int(c); k=int(k[0]) if k else None; ts,t=P.load(f); md=ts[4:8]; yr=int(ts[:4])
    if not((yr==c-1 and md>="1101") or (yr==c and md<="0114")): print("date drop",f.stem,ts[:8]); continue
    for i,(n,name,pos) in enumerate(P.tank(t) if s=="tank" else P.walter(t)):
        n=n or OFF[k]+i; cov[s,c].add(n); pos=ALIAS.get(pos,pos)
        if pos in("QB","RB","WR","TE"): src[c][NICK0.get(nn(name),nn(name))].setdefault("pos",pos); src[c][NICK0.get(nn(name),nn(name))].setdefault("p",{}).setdefault(s,n); src[c][NICK0.get(nn(name),nn(name))]["name"]=name
def depth(v):   # deepest pick reached with no hole bigger than a page break
    d=0
    for x in sorted(v):
        if x-d>4: break
        d=x
    return d
D={k:depth(v) for k,v in cov.items()}; print("depths",{f"{s}{c}":d for (s,c),d in sorted(D.items(),key=lambda z:z[0][1])})
con=sqlite3.connect(f"file:{(FF/'projections/prospect-db/prospect.sqlite').as_posix()}?mode=ro",uri=True)
dr=pd.read_sql("select season,pick,gsis_id,pfr_player_name name,position pos from nfl_draft_pick where season>=2013",con); dr["nn"]=dr.name.map(nn)
NICK={"pat mahomes":"patrick mahomes","mitch trubisky":"mitchell trubisky","marquise brown":"marquise brown","tez walker":"devontez walker","albert okwuegbunan":"albert okwuegbunam","emmanuel hall":"emanuel hall"}
UNDRAFTED={(2016,"ricky seals-jones"),(2016,"ricky seals jones"),(2020,"hunter bryant"),(2020,"jj taylor")}
rows=[]
for c in sorted(src):
    for key,v in src[c].items():
        pk=list(v["p"].values()); om=[D[s,c] for (s,cc) in D if cc==c and s not in v["p"] and D[s,c]>0]
        m=bmc.censored_median(pk,om); m=m if m is not None else float(np.median(pk))
        w=dr[dr.season.between(c,c+3)]; h=w[w.nn==NICK.get(key,key)]; how="exact"
        if h.empty:
            a=key.split(); z=w[(w.nn.str.split().str[-1]==a[-1])&(w.nn.str[0]==a[0][0])&w.pos.isin(["QB","RB","WR","TE","FB"])]; h,how=z,"fuzzy"
        if (c,key) in UNDRAFTED: h=h.iloc[:0]
        h=h.sort_values("season").head(1); g=h.iloc[0] if len(h) else None
        rows.append(dict(cls=c,name=v["name"],nn=key,pos=v["pos"],mock=m,n=len(pk),how=how if g is not None else "none",dcls=g.season if g is not None else np.nan,pick=g.pick if g is not None else np.nan,dname=g["name"] if g is not None else "",dpos=g.pos if g is not None else "",gsis=g.gsis_id if g is not None else ""))
R=pd.DataFrame(rows); R.to_csv(H/"rows.csv",index=False); print(R.groupby("cls").size().to_dict(),len(R))
print("FUZZY");print(R[R.how=="fuzzy"][["cls","name","pos","dname","dpos","dcls"]].to_string()); print("LATER/POS");print(R[(R.how=="exact")&((R.dpos!=R.pos)|(R.dcls>R.cls+1))][["cls","name","pos","dname","dpos","dcls"]].to_string())
print("NONE",[f"{r.cls} {r['name']}" for _,r in R[R.how=="none"].iterrows()])
