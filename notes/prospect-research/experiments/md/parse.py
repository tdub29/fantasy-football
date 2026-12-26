import re,gzip,html,pathlib,json,collections
R=pathlib.Path(__file__).resolve().parent/"raw"
def text(s): return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',s))).strip()
def load(f):
    b=f.read_bytes(); ts=b[7:21].decode(); b=b[b.index(b"-->")+3:]
    if b[:2]==b"\x1f\x8b": b=gzip.decompress(b)
    return ts,b.decode("utf-8","replace")
def tank(t):
    r=re.findall(r'mock-row-pick-number">(\d+)<.*?mock-row-name">([^<]+)<.*?mock-row-school-position">([^<]+)<',t,re.S)
    if r: return [(int(p),text(n),text(s).split('|')[0].strip()) for p,n,s in r]
    r=re.findall(r'pick-container">(\d+)</div>.*?</td><td>.*?</td><td>(.*?)</td><td>([A-Z/0-9]+)</td>',t,re.S)
    return [(int(p),text(n),q) for p,n,q in r]
POS=r'(QB|RB|HB|TB|WR|TE|FB|OT|G|C|OG|OL|T|DE|DT|NT|DL|OLB|ILB|LB|MLB|CB|S|FS|SS|DB|K|P|EDGE|DE/OLB|OLB/DE|DE/DT|DT/DE|[A-Z]{1,4}/[A-Z]{1,4}|RB/WR|TE/WR|WR/TE|WR/RB)'
def walter(t):
    o=[]
    a=re.findall(r'id="ovrl_(\d+)"(.*?)(?=<p[ >]|<td align|<br)',t,re.S)
    for n,b in a:
        b=re.sub(r'<a class="wf-teamhub-link".*?</a>',' ',b,flags=re.S); m=re.search(r'([A-Z][^:,]{3,40}?)\s*,\s*'+POS+r'\s*,\s*([^,]{2,40})',text(b).lstrip(' :'))
        if m:o.append((int(n),m.group(1).strip(' :'),m.group(2)))
    if len(o)>=8: return o
    o=[]
    for b in re.findall(r'<b>(.*?)</b>',t,re.S):
        x=text(b)
        if len(x)>200: x=x[:200]
        m=re.match(r"^(?:\d+\. *)?[A-Z][^:]{3,60}:\s*(.+?)\s*,\s*"+POS+r"\s*,\s*(.+)$",x)
        if m:o.append((None,m.group(1),m.group(2)))
    return o
if __name__=="__main__":
    for f in sorted(R.glob("*.html")):
        ts,t=load(f); r=tank(t) if f.name.startswith("tank") else walter(t)
        n=[x[0] for x in r if x[0]]
        print(f.stem,ts[:8],len(r),(min(n),max(n)) if n else "seq",[(x[1],x[2]) for x in r[:2]],r[-1][1:] if r else "",sum(x[2] in("QB","RB","WR","TE","HB") for x in r))
