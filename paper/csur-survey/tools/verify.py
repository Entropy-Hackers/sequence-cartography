"""Look every wanted reference up (Crossref) and keep the record it returns.
   python -I verify.py wanted.tsv records.json"""
import concurrent.futures as cf, difflib, json, re, sys, time, unicodedata, urllib.parse, urllib.request
def norm(s): return re.sub(r'[^a-z0-9 ]','',unicodedata.normalize('NFKD',re.sub(r'<[^>]+>','',s or '')).encode('ascii','ignore').decode().lower())
def get(u):
    for k in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'reference-check/1.0'}),timeout=40))
        except Exception as e: err=e; time.sleep(2*(k+1))
    return {'error':str(err)}
def one(row):
    key,title,author,year=row
    q=urllib.parse.urlencode({'query.bibliographic':f'{title} {author}','rows':6})
    r=get('https://api.crossref.org/works?'+q)
    best=None
    for it in r.get('message',{}).get('items',[]):
        t=(it.get('title') or [''])[0]; sub=' '.join(it.get('subtitle') or [])
        sim=max(difflib.SequenceMatcher(None,norm(title),norm(x)).ratio() for x in (t,f'{t} {sub}'))
        fam=[norm(a.get('family','')) for a in it.get('author',[]) or it.get('editor',[])]
        au=any(norm(author).split()[-1] in f for f in fam)
        ys=[it.get(k,{}).get('date-parts',[[None]])[0][0] for k in ('published-print','issued','published-online')]
        yr=any(y and abs(y-int(year))<=1 for y in ys)
        s=sim+.25*au+.15*yr
        if best is None or s>best[0]: best=(s,sim,au,yr,it)
    if not best: return key,{'ok':False,'why':r.get('error','nothing')}
    s,sim,au,yr,it=best
    return key,{'ok':sim>.86 and au and yr,'sim':round(sim,2),'author':au,'year':yr,'item':{k:it.get(k) for k in ('DOI','type','title','subtitle','author','editor','container-title','event','volume','issue','page','article-number','issued','published-print','published-online','publisher','ISBN','URL')}}
rows=[l.rstrip('\n').split('\t') for l in open(sys.argv[1]) if l.strip()]
try: old=json.load(open(sys.argv[2]))
except Exception: old={}
todo=[r for r in rows if not old.get(r[0],{}).get('ok')]
with cf.ThreadPoolExecutor(3) as ex:
    for k,v in ex.map(one,todo): old[k]=v
json.dump(old,open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
want={r[0]:r for r in rows}
for k,v in old.items():
    if not v['ok']:
        it=v.get('item',{}); print('??',k,'|',want.get(k,['','',''])[1][:60],'->',(it.get('title') or ['-'])[0][:70],it.get('DOI'),v.get('sim'),v.get('author'),v.get('year'))
print(sum(v['ok'] for v in old.values()),'of',len(old),'verified')
