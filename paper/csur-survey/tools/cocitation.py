"""How often are landmark works of different fields cited together?
Citing works from OpenCitations (no key), intersected here.   python -I cocitation.py out.json"""
import itertools,json,sys,time,urllib.request
L={'db: Bancilhon+ 1981':'10.1145/319628.319634','db: Halevy 2001':'10.1007/s007780100054','db: lenses 2007':'10.1145/1232420.1232424','info: Blackwell 1953':'10.1214/aoms/1177729032','info: Bertschinger+ 2014':'10.3390/e16042161','info flow: Barwise+ 1997':'10.1017/cbo9780511895968','inverse: Takens 1981':'10.1007/bfb0091924','inverse: Gardner 2006':'10.1017/cbo9781107341029','sheaf: Abramsky+ 2011':'10.1088/1367-2630/13/11/113036','vis: Mackinlay 1986':'10.1145/22949.22950','vis: Baldonado+ 2000':'10.1145/345513.345271','vis: Roberts 2007':'10.1109/cmv.2007.20','cogn: Larkin+Simon 1987':'10.1111/j.1551-6708.1987.tb00863.x','cogn: Zhang+Norman 1994':'10.1207/s15516709cog1801_3','learn: Ainsworth 2006':'10.1016/j.learninstruc.2006.03.001','infosci: Bates 1989':'10.1108/eb024320','model: Finkelstein+ 1994':'10.1109/32.310667','philos: Suarez 2004':'10.1086/421415'}
def citing(d):
    for k in range(3):
        try:
            r=json.load(urllib.request.urlopen(urllib.request.Request('https://api.opencitations.net/index/v2/citations/doi:'+d,headers={'User-Agent':'literature-harvest/1.0'}),timeout=170))
            return {x['citing'].split()[0] if 'omid' in x['citing'] else x['citing'] for x in r}
        except Exception as e: err=e; time.sleep(4)
    print('  failed',d,err,flush=True); return None
S={}
for k,d in L.items(): S[k]=citing(d); print(k,None if S[k] is None else len(S[k]),flush=True)
P=[(a,b,len(S[a]&S[b])) for a,b in itertools.combinations(L,2) if S[a] is not None and S[b] is not None]
json.dump({'date':time.strftime('%Y-%m-%d'),'source':'OpenCitations Index v2','dois':L,'citing':{k:None if v is None else len(v) for k,v in S.items()},'pairs':P},open(sys.argv[1],'w'),indent=1)
ks=[k for k in L if S[k] is not None]; M={(a,b):c for a,b,c in P}
for i,a in enumerate(ks): print(f'{i:2} {a:24}',' '.join('   .' if a==b else f'{M.get((a,b),M.get((b,a))):>4}' for b in ks))
