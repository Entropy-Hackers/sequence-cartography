"""own-publications.bib: what OpenAlex lists under the ORCID, with the records
of Crossref (DataCite for Zenodo and arXiv). python -I ownbib.py"""
import concurrent.futures as cf, importlib.util, json, re, time, urllib.request
src=open('makebib.py').read()
ns={}; exec(src[src.index('def tex(s):'):src.index('def get(doi):')],{'html':__import__('html'),'re':re},ns); tex=ns['tex']
def fetch(w):
    doi=(w['doi'] or '').replace('https://doi.org/','')
    if not doi: return w,None
    for u,p in ((f'https://api.crossref.org/works/{doi}','cr'),(f'https://api.datacite.org/dois/{doi}','dc')):
        for k in range(3):
            try:
                d=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'reference-check/1.0'}),timeout=40)); return w,(p,d['message'] if p=='cr' else d['data']['attributes'])
            except urllib.error.HTTPError as e:
                if e.code==404: break
                time.sleep(2)
            except Exception: time.sleep(2)
    return w,None
T={'journal-article':'article','proceedings-article':'inproceedings','book-chapter':'incollection','book':'book','posted-content':'misc','proceedings':'proceedings'}
works=json.load(open('own-openalex.json'))['results']
with cf.ThreadPoolExecutor(3) as ex: got=list(ex.map(fetch,works))
out,left,used=[],[],{}
for w,r in sorted(got,key=lambda x:(x[0]['publication_year'] or 0,x[0]['title'] or '')):
    if not r: left.append(f"{w['publication_year']} {w['title']}"); continue
    p,m=r; f={}
    if p=='cr':
        au=' and '.join(tex((a.get('family','')+', '+a.get('given','')).strip(', ')) if a.get('family') else '{'+tex(a.get('name',''))+'}' for a in m.get('author') or [])
        title=tex((m.get('title') or [''])[0]); y=next((m.get(k,{}).get('date-parts',[[None]])[0][0] for k in ('published-print','issued','published-online') if m.get(k)),None) or w['publication_year']
        typ=T.get(m.get('type'),'misc'); c=tex((m.get('container-title') or [''])[0])
        f={'author':au,'title':title,'year':str(y),('journal' if typ=='article' else 'booktitle' if typ.startswith('in') else 'howpublished'):c,'volume':m.get('volume'),'number':m.get('issue'),'pages':(m.get('page') or '').replace('-','--'),'doi':m['DOI'],'x-verified':'Crossref'}
    else:
        typ='misc'; f={'author':' and '.join(tex(c['name']) for c in m['creators']),'title':tex(m['titles'][0]['title']),'year':str(m.get('publicationYear')),'howpublished':tex(m.get('publisher') if isinstance(m.get('publisher'),str) else (m.get('publisher') or {}).get('name','')),'doi':m['doi'],'x-verified':'DataCite'}
    mine=bool(re.search(r'M(ü|u|ue)ller|Mueller',f['author']))
    if not mine: f['x-check']='no author of this name in the record: check whether it belongs here'
    first=re.sub(r'\W','',(f['author'].split(',')[0] or 'anon').lower().encode('ascii','ignore').decode()) or 'anon'; key=f"{first}{f['year']}{re.sub(chr(92)+'W','',(f['title'].split() or ['x'])[0].lower().encode('ascii','ignore').decode())}"
    used[key]=used.get(key,0)+1; key+='' if used[key]==1 else 'abcdefgh'[used[key]-1]
    out.append('@'+typ+'{'+key+',\n'+',\n'.join(f'  {a} = {{{b}}}' for a,b in f.items() if b)+'\n}')
open('../own-publications.bib','w').write('% Publications listed by OpenAlex under ORCID 0000-0002-9691-4872 (25 November 2026).\n% Incomplete before about 2005; some recent records may be attributed wrongly (x-check).\n\n'+'\n\n'.join(out)+'\n\n% Listed without a DOI, not written as records:\n'+'\n'.join('%   '+l for l in left)+'\n')
print(len(out),'records,',len(left),'without;',sum('x-check' in o for o in out),'to check')
