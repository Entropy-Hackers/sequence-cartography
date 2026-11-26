"""Preliminary harvest, reproducible: counts and most cited records per stratum.
   python -I harvest.py harvest.json     (OpenAlex, no key, no e-mail; title+abstract search)
   plus: articles in ACM Computing Surveys (ISSN 0360-0300) by title words (Crossref)."""
import datetime,json,sys,time,urllib.parse,urllib.request
Q={
 'D1 math: structure/dimension':'"intrinsic dimension" survey',
 'D1 math: local-to-global':'sheaf AND ("data fusion" OR "data integration" OR contextuality)',
 'D2 information: comparison of observations':'"Blackwell order" OR "comparison of experiments"',
 'D2 information: synergy':'"partial information decomposition"',
 'D3 databases: determinacy':'"view determinacy" OR "views and queries: determinacy" OR "query determinacy"',
 'D3 databases: view update / bx':'"bidirectional transformation" OR "view update problem"',
 'D3 databases: lossless / information capacity':'"lossless decomposition" OR "lossless join" OR "information capacity" AND schema',
 'D3 KR: formal concept analysis survey':'"formal concept analysis" survey',
 'D4 visualization theory':'("theory of visualization" OR "visualization theory" OR "theoretical foundations") AND "information visualization"',
 'D4 multiple views':'"multiple views" AND visualization AND ("coordinated" OR "composite")',
 'D5 exploratory search/navigation':'("exploratory search" OR "information foraging" OR "sensemaking") AND (survey OR review)',
 'D6 external representations':'"external representations" AND (problem solving OR learning)',
 'D6 multiple representations learning':'"multiple representations" AND learning AND (review OR "meta-analysis")',
 'D6 distributed cognition':'"distributed cognition" review',
 'D7 cartography theory':'"cartographic theory" OR "theory of maps" OR "spatialization of information" OR "map-like visualization"',
 'D8 semiotics of visualization':'semiotics AND (visualization OR diagrams) AND theory',
 'D8 scientific representation':'"scientific representation" AND (structural OR inferential)',
 'X multi-view modelling':'("multi-view modelling" OR "multi-view modeling" OR viewpoints) AND consistency AND (survey OR review)',
 'X inverse: tomography from projections':'"discrete tomography" OR "reconstruction from projections" uniqueness',
 'X identifiability from several views':'"multi-view" AND identifiability',
 'Z whole: structure+representation+navigation':'"multiple representations" AND navigation AND "information structure"',
 'Z whole: theory of representation across disciplines':'"theory of representation" AND (interdisciplinary OR integrative) AND (survey OR review)',
}
def get(u):
    for k in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'literature-harvest/1.0'}),timeout=60))
        except Exception as e: err=e; time.sleep(3*(k+1))
    return {'error':str(err)}
out={'date':datetime.date.today().isoformat(),'openalex':{},'csur':{}}
for n,q in Q.items():
    row={'query':q}
    for tag,f in (('all',''),('reviews',',type:review')):
        r=get('https://api.openalex.org/works?'+urllib.parse.urlencode({'filter':'title_and_abstract.search:'+q.replace(',',' ')+f,'sort':'cited_by_count:desc','per-page':12,'select':'id,doi,title,publication_year,cited_by_count,type,primary_location'}))
        row[tag]={'count':r.get('meta',{}).get('count'),'error':r.get('error'),'top':[{'title':w['title'],'year':w['publication_year'],'doi':w['doi'],'cited':w['cited_by_count']} for w in r.get('results',[])]}
        time.sleep(.3)
    out['openalex'][n]=row; print(n,'|',row['all']['count'],'| reviews',row['reviews']['count'],row['all']['error'] or '')
for t in ('representation','visualization','views','navigation exploratory search','information theory','database views','sheaf category theory','formal concept analysis','dimension reduction intrinsic dimension','cognition human understanding','diagrams','maps cartography','knowledge representation ontology','multi-view','provenance','narrative storytelling','hypertext','topological data analysis','bidirectional transformations','schema matching data integration'):
    r=get('https://api.crossref.org/works?'+urllib.parse.urlencode({'filter':'issn:0360-0300,type:journal-article','query.title':t,'rows':15,'select':'DOI,title,issued,is-referenced-by-count'}))
    out['csur'][t]=[{'doi':i['DOI'],'title':(i.get('title') or [''])[0],'year':i.get('issued',{}).get('date-parts',[[None]])[0][0],'cited':i.get('is-referenced-by-count')} for i in r.get('message',{}).get('items',[])]
    time.sleep(.3)
json.dump(out,open(sys.argv[1],'w'),ensure_ascii=False,indent=1)
