"""references.bib from the records Crossref returned; nothing is written from memory.
MANUAL entries say where they were checked."""
import html,json,re
REN={'bach2015multiple':'knapp2018multiview','rau2024more':'rexigel2024more','chalmers1993gis':'chalmers1993landscape','bolstad1992tversky':'tversky1981distortions','edwards2005aggregation':'rijsbergen2004geometry','bogacz2020view':'lyi2021comparative','polya1945':'mancosu2008philosophy','erdos1946':'lemke2003reconstructing','gronau2017':'gardner1997discrete','kuba1999discrete':'herman1999discrete','bosca2021dissimilarity':'burges2010dimension','kolchinsky2025unique':'banerjee2025unique','elmasri1986batini':'batini1986comparative','mackay1969':'mackay1969information','jamnik2021':'jamnik2021endowing','hentschel2026':'hentschel2026align'}
DROP={'miller1993capacity','norman1993smart','mackay2006','lakoff2000','hahn2025knapp','tufte1983','ryu2003coordination','weaver2004building','kaczmarz1979radon','hogan2018composite','zhou2016visualization','schueler2021survey','simon1978forms','hornbaek2020interaction','xu2025navigation','poibeau2021structure','adriaans2008philosophy'}
YEAR={'purchase2008theoretical':2008,'convertino2003exploring':2003,'dodge2001mapping':2003,'mayer2009multimedia':2009}
MANUAL=r'''
@misc{raggi2022rst, author={Raggi, Daniel and Stapleton, Gem and Jamnik, Mateja and Stockdill, Aaron and Garcia Garcia, Grecia and Cheng, Peter C.-H.}, title={Representational Systems Theory: A Unified Approach to Encoding, Analysing and Transforming Representations}, year={2022}, howpublished={arXiv:2206.03172}, x-verified={arXiv API}}
@misc{raggi2025structure, author={Raggi, Daniel and Stapleton, Gem and Jamnik, Mateja and Stockdill, Aaron and Garcia Garcia, Grecia and others}, title={Structure Transfer: an Inference-Based Calculus for the Transformation of Representations}, year={2025}, howpublished={arXiv:2509.03249}, x-verified={arXiv API}}
@misc{shani2026concepts, author={Shani, Chen}, title={Toward a Unified Mathematics of Concepts}, year={2026}, howpublished={arXiv:2609.24554}, x-verified={arXiv API}}
@misc{jakovac2026structural, author={Jakov{\'a}c, Antal and Telcs, Andr{\'a}s}, title={A Structural Theory of Cognitive Representation and Problem Solving: Contexts, Invariance, and the Knowledge Space}, year={2026}, howpublished={arXiv:2610.12306}, x-verified={arXiv API}}
@misc{yao2023multiview, author={Yao, Dingling and Xu, Danru and Lachapelle, S{\'e}bastien and Magliacane, Sara and Taslakian, Perouz and others}, title={Multi-View Causal Representation Learning with Partial Observability}, year={2023}, howpublished={arXiv:2311.04056}, x-verified={arXiv API}}
@misc{parsons2026design, author={Parsons, Paul C. and Gray, Colin M. and Baigelenov, Ali}, title={Design Knowledge in Data Visualization: Mapping the Epistemic Landscape}, year={2026}, howpublished={arXiv:2608.08270}, x-verified={arXiv API}}
@misc{lyu2025pid, author={Lyu, Aobo and Clark, Andrew and Raviv, Netanel}, title={Multivariate Partial Information Decomposition: Constructions, Inconsistencies, and Alternative Measures}, year={2025}, howpublished={arXiv:2508.05530}, x-verified={arXiv API}}
@misc{rebbin2025bits, author={Rebbin, D. and Down, K. J. A. and Varley, T. F. and Ince, R. and Canales-Johnson, A.}, title={Inferring Mechanisms from Bits: Promises and Pitfalls of Higher-Order Information in Cognitive Science}, year={2025}, howpublished={arXiv:2512.02671}, x-verified={arXiv API}}
@misc{rodrigues2015survey, author={Rodrigues-Jr, Jose and Zaina, Luciana and Oliveira, Maria and Brandoli, Bruno and Traina, Agma}, title={A Survey on Information Visualization in Light of Vision and Cognitive Sciences}, year={2015}, howpublished={arXiv:1505.07079}, x-verified={arXiv API}}
@book{dretske1981knowledge, author={Dretske, Fred}, title={Knowledge and the Flow of Information}, publisher={MIT Press}, year={1981}, x-verified={Open Library; year there 1983, Crossref has a review of the 1981 book}}
@book{shimojima2015semantic, author={Shimojima, Atsushi}, title={Semantic Properties of Diagrams and Their Cognitive Potentials}, publisher={CSLI Publications}, year={2015}, x-verified={Open Library}}
@book{daston2007objectivity, author={Daston, Lorraine and Galison, Peter}, title={Objectivity}, publisher={Zone Books}, year={2007}, x-verified={Open Library}}
@book{kent1978data, author={Kent, William}, title={Data and Reality}, publisher={North-Holland}, year={1978}, x-verified={Open Library}}
@book{robinson1976nature, author={Robinson, Arthur H. and Petchenik, Barbara Bartz}, title={The Nature of Maps}, publisher={University of Chicago Press}, year={1976}, x-verified={Open Library lists the first author only; second author to verify}}
@book{goodman1976languages, author={Goodman, Nelson}, title={Languages of Art}, year={1976}, publisher={Hackett}, x-verified={Open Library; publisher not confirmed there}}
@book{cassirer1923philosophie, author={Cassirer, Ernst}, title={Philosophie der symbolischen Formen}, year={1923}, publisher={not confirmed}, x-verified={Open Library; original publisher not confirmed}}
@book{maceachren1995how, author={MacEachren, Alan M.}, title={How Maps Work}, publisher={Guilford Press}, year={1995}, x-verified={Open Library}}
@book{simon1969sciences, author={Simon, Herbert A.}, title={The Sciences of the Artificial}, publisher={MIT Press}, year={1969}, x-verified={Open Library}}
@book{korzybski1933science, author={Korzybski, Alfred}, title={Science and Sanity}, year={1933}, publisher={International Non-Aristotelian Library}, x-verified={Open Library}}
'''
def tex(s):
    s=html.unescape(html.unescape(html.unescape(s or ''))); s=re.sub(r'</?[a-zA-Z/][^>]*>','',s); s=re.sub(r'\s+',' ',s).strip()
    for a,b in (('‐','-'),('‑','-'),('–','--'),('—','---'),('’',"'"),('‘','`'),('“','``'),('”',"''"),('&',r'\&'),('_',r'\_'),('%',r'\%'),('#',r'\#')): s=s.replace(a,b)
    return s
rec={}
for f in ('records.json','records2.json','records3.json','records-doi.json'): rec.update({k:v for k,v in json.load(open(f)).items() if v['ok']})
T={'journal-article':'article','proceedings-article':'inproceedings','book-chapter':'incollection','book':'book','monograph':'book','edited-book':'book','reference-book':'book','posted-content':'misc','report':'techreport'}
out=[]
man=set(re.findall(r'@\w+\{([^,]+),',MANUAL))
for k,v in sorted(rec.items()):
    if k in DROP or REN.get(k,k) in man: continue
    it=v['item']; typ=T.get(it.get('type'),'misc')
    au=lambda key:' and '.join(tex((a.get('family','')+', '+a.get('given','')).strip(', ')) if a.get('family') else '{'+tex(a.get('name',''))+'}' for a in it.get(key) or [])
    title=tex((it.get('title') or [''])[0]); sub=tex((it.get('subtitle') or [''])[0]) if it.get('subtitle') else ''
    if sub and sub.lower() not in title.lower(): title+=': '+sub
    title=re.sub(r'(?<![{\w])([A-Z][a-z]*[A-Z][A-Za-z]*|[A-Z]{2,}[A-Za-z0-9]*)',r'{\1}',title)
    y=YEAR.get(k) or next((it[p]['date-parts'][0][0] for p in ('published-print','issued','published-online') if it.get(p) and it[p].get('date-parts',[[None]])[0][0]),None)
    f={'author':au('author'),'editor':au('editor') if not it.get('author') else '','title':title,'year':str(y or '')}
    c=tex((it.get('container-title') or [''])[0])
    if typ=='article': f['journal']=c
    elif typ in('inproceedings','incollection'): f['booktitle']=c
    for a,b in (('volume','volume'),('issue','number'),('page','pages')):
        if it.get(a): f[b]=re.sub('-+','--',tex(str(it[a])))
    if it.get('article-number') and not it.get('page'): f['pages']='Art. '+tex(str(it['article-number']))
    if typ in('book','techreport'): f['publisher' if typ=='book' else 'institution']=tex(it.get('publisher'))
    f['doi']=it['DOI']; f['x-verified']='Crossref'
    out.append('@'+typ+'{'+REN.get(k,k)+',\n'+',\n'.join(f'  {a} = {{{b}}}' for a,b in f.items() if b)+'\n}')
open('../references.bib','w').write('% Generated by tools/makebib.py; x-verified says where each record was checked.\n\n'+'\n\n'.join(out)+'\n'+MANUAL)
print(len(out),'Crossref +',len(man),'manual')
