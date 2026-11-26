import json,sys,urllib.request,time
out={}
for l in open(sys.argv[1]):
    k,d=l.split()
    for t in range(3):
        try: m=json.load(urllib.request.urlopen(urllib.request.Request('https://api.crossref.org/works/'+d,headers={'User-Agent':'reference-check/1.0'}),timeout=40))['message']; break
        except Exception as e: m=None; err=e; time.sleep(2)
    if not m: print('??',k,d,err); continue
    out[k]={'ok':True,'item':{x:m.get(x) for x in ('DOI','type','title','subtitle','author','editor','container-title','volume','issue','page','article-number','issued','published-print','published-online','publisher')}}
    print(k,'|',(m.get('title') or [''])[0][:80],'|',[a.get('family') for a in m.get('author') or m.get('editor') or []][:3],m.get('issued',{}).get('date-parts'))
json.dump(out,open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
