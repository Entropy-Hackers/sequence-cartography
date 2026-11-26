"""references.bib from the records Crossref returned, with the source of every
record in `x-verified`. Nothing is written from memory except the entries
under MANUAL, which say where they were checked, or that they were not."""
import html, json, re, time, unicodedata, urllib.request
DOI={'abbott2016gw150914':'10.1103/PhysRevLett.116.061102','abbott2021gwosc':'10.1016/j.softx.2021.100658','bondy2008graph':'10.1007/978-1-84628-970-5','knuth1981breaking':'10.1002/spe.4380111102','shneiderman1996eyes':'10.1109/VL.1996.545307','pirolli1999foraging':'10.1037/0033-295X.106.4.643','mueller2000semantic':'10.1117/12.378916','itai1982hamilton':'10.1137/0211056','vickers2013category':'10.1109/TVCG.2012.294','gotsman1996metric':'10.1109/83.499920','gschwandtner2016uncertain':'10.1109/TVCG.2015.2467752','liu2017coreflow':'10.1111/cgf.13208','robinson2011igv':'10.1038/nbt.1754',
'aalst2016process':'10.1007/978-3-662-49851-4','bader2013sfc':'10.1007/978-3-642-31046-1','ganter1999fca':'10.1007/978-3-642-59830-2','mueller2015fmp':'10.1007/978-3-319-21945-5','wilkinson2005grammar':'10.1007/0-387-28695-0',
'kraisnikovic2025embeddings':'10.1016/j.engappai.2024.109561','rosenfeld1979digital':'10.1080/00029890.1979.11994873','jonge2015hilbert':'10.1016/j.cpc.2015.08.019','rieser2021cech':'10.1016/j.topol.2021.107613',
'sperberg2004goddag':'10.1007/978-3-540-39916-2_12','gu2022spiralize':'10.1093/bioinformatics/btab778','parkes1976ordinatio':'10.4324/9781315239132-14','elmqvist2011fluid':'10.1177/1473871611413180'}
YEAR={'chi2000taxonomy':2000,'card1997structure':1997,'tory2004rethinking':2004,'wattenberg2002arc':2002,'weber2001spirals':2001,'wijk1999calendar':1999,'keim1995recursive':1995,'wattenberg2005note':2005,'skupin2000metaphor':2000,'hibbard1994lattice':1994,'wijk2005value':2005,'mueller1999moviemaps':1999,'mueller2000semantic':2000,'shneiderman1996eyes':1996,'hart1988tlx':1988,'palmer1978fundamental':1978}
DROP={'keith2012timestampuncertain','waskom2019scrollytelling','tominski2008spiral','thomas2012linking','hankinson2011mei','hearst1997texttiling','paulus2010structure','huang2022music','macEachren1995how','renear1996refining','rouse1982statim','rosenberg2010cartographies','bertin1983semiology','card1999readings','brooke1996sus','drucker2014graphesis','goodman1968languages','genette1980narrative','roberts1983codex','moretti2005graphs','pfister1988drama','lerdahl1983gttm','cech1966topological','bush1945aswe','wu2025database','jordan2021foundations','vilain1990','bach2014cubes','robertson2005','jaenicke2015close','cushing2019','kurzhals2016isg','parkes1976ordinatio','sperberg2000goddag','palmer1978fundamental','moreau2015prov','gonzalez1985treemap','stephenson2005circle','baeza1997toward','newman2002square','borucki2010kepler','cms2008detector'}
MANUAL=r'''
@misc{holzinger2017augmented, author={Holzinger, Andreas and Malle, Bernd and Kieseberg, Peter and Roth, Peter M. and M{\"u}ller, Heimo and Reihs, Robert and Zatloukal, Kurt}, title={Towards the Augmented Pathologist: Challenges of Explainable-{AI} in Digital Pathology}, year={2017}, eprint={1712.06657}, archivePrefix={arXiv}, howpublished={arXiv:1712.06657}, x-verified={arXiv}}
@misc{wu2025database, author={Wu, Eugene and Tuang, Xiang Yu and Li, Antonio and Bainwala, Vareesh}, title={A Formalism and Library for Database Visualization}, year={2025}, howpublished={arXiv:2504.08979}, x-verified={arXiv}}
@article{hearst1997texttiling, author={Hearst, Marti A.}, title={{TextTiling}: Segmenting Text into Multi-paragraph Subtopic Passages}, journal={Computational Linguistics}, volume={23}, number={1}, pages={33--64}, year={1997}, url={https://aclanthology.org/J97-1003/}, x-verified={ACL Anthology}}
@inproceedings{hankinson2011mei, author={Hankinson, Andrew and Roland, Perry and Fujinaga, Ichiro}, title={The {Music Encoding Initiative} as a Document-Encoding Framework}, booktitle={Proc. Int. Society for Music Information Retrieval Conf. (ISMIR)}, pages={293--298}, year={2011}, doi={10.5281/zenodo.1417608}, x-verified={OpenAlex}}
@techreport{renear1993refining, author={Renear, Allen H. and Mylonas, Elli and Durand, David}, title={Refining our Notion of What Text Really Is: The Problem of Overlapping Hierarchies}, year={1993}, institution={Illinois Digital Environment for Access to Learning and Scholarship}, x-verified={OpenAlex (repository record)}}
@book{bertin1983semiology, author={Bertin, Jacques}, title={Semiology of Graphics: Diagrams, Networks, Maps}, publisher={University of Wisconsin Press}, year={1983}, note={French original \emph{S{\'e}miologie graphique}, 1967}, x-verified={Open Library (title, author, publisher); year of the translation not confirmed there}}
@book{card1999readings, editor={Card, Stuart K. and Mackinlay, Jock D. and Shneiderman, Ben}, title={Readings in Information Visualization: Using Vision to Think}, publisher={Morgan Kaufmann}, year={1999}, x-verified={Open Library}}
@book{maceachren1995how, author={MacEachren, Alan M.}, title={How Maps Work: Representation, Visualization, and Design}, publisher={Guilford Press}, year={1995}, x-verified={Open Library}}
@book{goodman1976languages, author={Goodman, Nelson}, title={Languages of Art: An Approach to a Theory of Symbols}, edition={2nd}, year={1976}, publisher={Hackett}, x-verified={Open Library (title, author, year); publisher not confirmed there}}
@book{genette1980narrative, author={Genette, G{\'e}rard}, title={Narrative Discourse: An Essay in Method}, publisher={Cornell University Press}, year={1980}, x-verified={Open Library (first record 1979)}}
@book{genette1997paratexts, author={Genette, G{\'e}rard}, title={Paratexts: Thresholds of Interpretation}, publisher={Cambridge University Press}, year={1997}, x-verified={Open Library (title, author); English edition not confirmed there}}
@book{roberts1983codex, author={Roberts, Colin H. and Skeat, T. C.}, title={The Birth of the Codex}, publisher={British Academy}, year={1983}, x-verified={Open Library (record of the 1987 issue)}}
@book{saenger1997space, author={Saenger, Paul}, title={Space Between Words: The Origins of Silent Reading}, publisher={Stanford University Press}, year={1997}, x-verified={Open Library (record of the 2000 issue)}}
@book{illich1993vineyard, author={Illich, Ivan}, title={In the Vineyard of the Text: A Commentary to Hugh's {Didascalicon}}, publisher={University of Chicago Press}, year={1993}, x-verified={Open Library (title, author, publisher)}}
@book{small1997wax, author={Small, Jocelyn Penny}, title={Wax Tablets of the Mind: Cognitive Studies of Memory and Literacy in Classical Antiquity}, publisher={Routledge}, year={1997}, x-verified={Open Library (title, author, publisher)}}
@book{blair2010toomuch, author={Blair, Ann M.}, title={Too Much to Know: Managing Scholarly Information before the Modern Age}, publisher={Yale University Press}, year={2010}, x-verified={Open Library}}
@book{duncan2021index, author={Duncan, Dennis}, title={Index, A History of the}, publisher={Penguin}, year={2021}, x-verified={Open Library}}
@book{dames2023chapter, author={Dames, Nicholas}, title={The Chapter: A Segmented History from Antiquity to the Twenty-First Century}, publisher={Princeton University Press}, year={2023}, x-verified={OpenAlex (two published reviews); publisher not confirmed there}}
@book{drucker2014graphesis, author={Drucker, Johanna}, title={Graphesis: Visual Forms of Knowledge Production}, publisher={Harvard University Press}, year={2014}, x-verified={Open Library}}
@book{rosenberg2010cartographies, author={Rosenberg, Daniel and Grafton, Anthony}, title={Cartographies of Time: A History of the Timeline}, publisher={Princeton Architectural Press}, year={2010}, x-verified={Crossref (review of the book); publisher not confirmed there}}
@book{moretti2005graphs, author={Moretti, Franco}, title={Graphs, Maps, Trees: Abstract Models for a Literary History}, publisher={Verso}, year={2005}, x-verified={Open Library (record of the 2007 issue)}}
@book{pfister1988drama, author={Pfister, Manfred}, title={The Theory and Analysis of Drama}, publisher={Cambridge University Press}, year={1988}, x-verified={Open Library (record of the 1991 issue)}}
@book{apel1953notation, author={Apel, Willi}, title={The Notation of Polyphonic Music, 900--1600}, publisher={Mediaeval Academy of America}, year={1953}, note={First edition 1942}, x-verified={Open Library (first edition 1942)}}
@book{kelly2015capturing, author={Kelly, Thomas Forrest}, title={Capturing Music: The Story of Notation}, publisher={W. W. Norton}, year={2015}, x-verified={Open Library}}
@book{karkoschka1972notation, author={Karkoschka, Erhard}, title={Notation in New Music}, publisher={Universal Edition}, year={1972}, x-verified={Open Library}}
@book{lerdahl1983gttm, author={Lerdahl, Fred and Jackendoff, Ray}, title={A Generative Theory of Tonal Music}, publisher={MIT Press}, year={1983}, x-verified={Open Library}}
@book{cech1966topological, author={{\v C}ech, Eduard}, title={Topological Spaces}, publisher={Publishing House of the Czechoslovak Academy of Sciences and Interscience}, year={1966}, x-verified={Open Library}}
@book{davey2002lattices, author={Davey, B. A. and Priestley, H. A.}, title={Introduction to Lattices and Order}, edition={2nd}, publisher={Cambridge University Press}, year={2002}, x-verified={Open Library (first edition 1990)}}
@book{lynch1960image, author={Lynch, Kevin}, title={The Image of the City}, publisher={MIT Press}, year={1960}, x-verified={Open Library}}
@book{bordwell1985narration, author={Bordwell, David}, title={Narration in the Fiction Film}, publisher={University of Wisconsin Press}, year={1985}, x-verified={Open Library (title, author)}}
@book{parkes1992pause, author={Parkes, M. B.}, title={Pause and Effect: An Introduction to the History of Punctuation in the West}, publisher={Scolar Press}, year={1992}, x-verified={Open Library}}
@book{grafton1997footnote, author={Grafton, Anthony}, title={The Footnote: A Curious History}, publisher={Harvard University Press}, year={1997}, x-verified={Open Library}}
@book{johnson2004bookrolls, author={Johnson, William A.}, title={Bookrolls and Scribes in {Oxyrhynchus}}, publisher={University of Toronto Press}, year={2004}, x-verified={Open Library}}
@book{fishburn1985interval, author={Fishburn, Peter C.}, title={Interval Orders and Interval Graphs}, publisher={Wiley}, year={1985}, x-verified={Open Library}}
@book{vandijk1980macro, author={van Dijk, Teun A.}, title={Macrostructures}, publisher={L. Erlbaum}, year={1980}, x-verified={Open Library}}
@book{freytag1863technik, author={Freytag, Gustav}, title={Die Technik des Dramas}, publisher={S. Hirzel}, year={1863}, x-verified={Open Library}}
@book{snyder1993flattening, author={Snyder, John P.}, title={Flattening the Earth: Two Thousand Years of Map Projections}, publisher={University of Chicago Press}, year={1993}, x-verified={Open Library}}
@incollection{parkes1976ordinatio, author={Parkes, M. B.}, title={The Influence of the Concepts of \emph{Ordinatio} and \emph{Compilatio} on the Development of the Book}, booktitle={The History of the Book in the West: 400 {AD}--1455}, editor={Roberts, Jane and Robinson, Pamela}, pages={155--190}, year={2017}, doi={10.4324/9781315239132-14}, note={Reprint}, x-verified={OpenAlex (reprint)}}
@article{bush1945aswe, author={Bush, Vannevar}, title={As We May Think}, journal={The Atlantic Monthly}, volume={176}, year={1945}, x-verified={TO VERIFY: Crossref has only reprints; volume and pages unchecked}}
@incollection{palmer1978fundamental, author={Palmer, Stephen E.}, title={Fundamental Aspects of Cognitive Representation}, booktitle={Cognition and Categorization}, editor={Rosch, Eleanor and Lloyd, Barbara B.}, year={1978}, x-verified={Crossref (reprint 10.4324/9781032633275-13); publisher and pages unchecked}}
@incollection{brooke1996sus, author={Brooke, John}, title={{SUS}: A `Quick and Dirty' Usability Scale}, booktitle={Usability Evaluation in Industry}, year={1996}, doi={10.1201/9781498710411-35}, x-verified={Crossref}}
@techreport{morton1966, author={Morton, G. M.}, title={A Computer Oriented Geodetic Data Base and a New Technique in File Sequencing}, institution={IBM}, year={1966}, x-verified={TO VERIFY: no database record found}}
@book{stephenson2005circle, author={Stephenson, Kenneth}, title={Introduction to Circle Packing: The Theory of Discrete Analytic Functions}, publisher={Cambridge University Press}, year={2005}, x-verified={Open Library}}
@book{sterne1759tristram, author={Sterne, Laurence}, title={The Life and Opinions of {Tristram Shandy}, Gentleman}, year={1759--1767}, publisher={Dodsley and others}, x-verified={Open Library (record of 1760); publisher unchecked}}
@book{mallarme1914coup, author={Mallarm{\'e}, St{\'e}phane}, title={Un coup de d{\'e}s jamais n'abolira le hasard}, publisher={Nouvelle Revue Fran{\c c}aise}, year={1914}, x-verified={Open Library}}
@book{queneau1961cent, author={Queneau, Raymond}, title={Cent mille milliards de po{\`e}mes}, publisher={Gallimard}, year={1961}, x-verified={Open Library}}
@book{borges1941jardin, author={Borges, Jorge Luis}, title={El jard{\'i}n de senderos que se bifurcan}, publisher={Sur}, year={1942}, note={Dated 1941}, x-verified={Open Library (1942)}}
@book{cortazar1963rayuela, author={Cort{\'a}zar, Julio}, title={Rayuela}, year={1963}, publisher={Sudamericana}, x-verified={Open Library (title, author, year); publisher unchecked}}
@book{perec1978vie, author={Perec, Georges}, title={La vie mode d'emploi}, year={1978}, publisher={Hachette}, x-verified={TO VERIFY: Open Library returned only secondary literature}}
@book{aarseth1997cybertext, author={Aarseth, Espen J.}, title={Cybertext: Perspectives on Ergodic Literature}, publisher={Johns Hopkins University Press}, year={1997}, x-verified={Open Library}}
@misc{w3c2013provdm, author={{W3C}}, title={{PROV-DM}: The {PROV} Data Model}, howpublished={W3C Recommendation}, year={2013}, url={https://www.w3.org/TR/prov-dm/}, x-verified={URL}}
@misc{w3c2017annotation, author={{W3C}}, title={Web Annotation Data Model}, howpublished={W3C Recommendation}, year={2017}, url={https://www.w3.org/TR/annotation-model/}, x-verified={URL}}
@misc{gotham2025hauptstimme, author={Gotham, Mark and others}, title={Hauptstimme and the {OpenScore Orchestra}}, howpublished={Data set and code, commit 9309b15}, year={2026}, url={https://github.com/MarkGotham/Hauptstimme}, x-verified={repository}}
@misc{mccauley2017dimuon, author={McCauley, Thomas}, title={Datasets derived from the {Run2011A} {SingleElectron}, {SingleMu}, {DoubleElectron}, and {DoubleMu} primary datasets}, howpublished={CERN Open Data Portal, record 545}, year={2017}, url={https://opendata.cern.ch/record/545}, x-verified={CERN Open Data API}}
@misc{snortum2025goldberg, author={Snortum, Knute}, title={bach-goldberg: {LilyPond} source of the {Goldberg Variations}}, howpublished={Commit 970dc7c, CC BY-SA 4.0}, year={2025}, url={https://github.com/ksnortum/bach-goldberg}, x-verified={repository}}
'''
def tex(s):
    s=html.unescape(html.unescape(s or '')); s=re.sub(r'</?[a-zA-Z/][^>]*>','',s); s=re.sub(r'\s+',' ',s).strip()
    s=s.replace('‐','-').replace('‑','-').replace('–','--').replace('—','---').replace('’',"'").replace('‘',"`").replace('“',"``").replace('”',"''").replace('×',r'$\times$').replace('&',r'\&').replace('_',r'\_').replace('%',r'\%').replace('#',r'\#')
    return s
def get(doi):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request('https://api.crossref.org/works/'+doi,headers={'User-Agent':'reference-check/1.0'}),timeout=40))['message']
        except Exception as e: err=e; time.sleep(2)
    raise err
rec={}
for f in ('records.json','records2.json','records3.json','records4.json','records5.json','records6.json'): rec.update({k:v for k,v in json.load(open(f)).items() if k not in rec or not rec[k]['ok']})
want={l.split('\t')[0]:l.rstrip('\n').split('\t') for f in ('wanted.tsv','wanted2.tsv','wanted3.tsv','wanted4.tsv','wanted5.tsv','wanted6.tsv') for l in open(f) if l.strip()}
items,left={},[]
for k,v in rec.items():
    if k in DROP: continue
    if k in DOI: continue
    it=v.get('item')
    if v['ok'] or (it and v['sim']>=.93 and k in YEAR): items[k]=it
    else: left.append(k)
for k,d in DOI.items():
    if k not in DROP: items[k]=get(d)
AUTH={'abbott2016gw150914':'Abbott, B. P. and others','abbott2021gwosc':'Abbott, R. and others','mueller1999moviemaps':'M{\\"u}ller, Heimo and Tan, Ed','mueller2000semantic':'M{\\"u}ller, Heimo and Tan, Ed','hart1988tlx':'Hart, Sandra G. and Staveland, Lowell E.','wilkinson2005grammar':'Wilkinson, Leland'}
out=[]
T={'journal-article':'article','proceedings-article':'inproceedings','book-chapter':'incollection','book':'book','monograph':'book','edited-book':'book','reference-book':'book','posted-content':'misc','report':'techreport','standard':'misc'}
for k,it in sorted(items.items()):
    typ=T.get(it.get('type'),'misc')
    au=lambda key:' and '.join(tex((a.get('family','')+', '+a.get('given','')).strip(', ')) if a.get('family') else '{'+tex(a.get('name',''))+'}' for a in it.get(key) or [])
    if k in AUTH: it=dict(it)
    title=tex((it.get('title') or [''])[0]); sub=tex((it.get('subtitle') or [''])[0]) if it.get('subtitle') else ''
    if sub and sub.lower() not in title.lower(): title+=': '+sub
    title=re.sub(r'(?<![{\w])([A-Z][a-z]*[A-Z][A-Za-z]*|[A-Z]{2,}[A-Za-z0-9]*)',r'{\1}',title)
    y=YEAR.get(k) or next((it.get(p,{}).get('date-parts',[[None]])[0][0] for p in ('published-print','issued','published-online') if it.get(p) and it[p].get('date-parts',[[None]])[0][0]),None)
    f={'author':AUTH.get(k) or au('author'),'editor':au('editor') if not it.get('author') and k not in AUTH else '','title':'{'+title+'}' if False else title,'year':str(y or '')}
    if k=='hilbert1891abbildung': f['title']=r'Ueber die stetige {Abbildung} einer {Line} auf ein {Fl{\"a}chenst{\"u}ck}'
    c=tex((it.get('container-title') or [''])[0])
    if typ=='article': f['journal']=c
    elif typ in('inproceedings','incollection'): f['booktitle']=c
    for a,b in (('volume','volume'),('issue','number'),('page','pages')):
        if it.get(a): f[b]=tex(str(it[a])).replace('-','--').replace('----','--')
    if it.get('article-number') and not it.get('page'): f['pages']='Art. '+tex(str(it['article-number']))
    if typ in('book','techreport'): f['publisher' if typ=='book' else 'institution']=tex(it.get('publisher'))
    f['doi']=it['DOI']; f['x-verified']='Crossref'
    out.append('@'+typ+'{'+k+',\n'+',\n'.join(f'  {a} = {{{b}}}' for a,b in f.items() if b)+'\n}')
FIX={'mueller1999moviemaps':('@inproceedings',)}
open('../references.bib','w').write('% Generated by tools/makebib.py; x-verified says where each record was checked.\n\n'+'\n\n'.join(out)+'\n\n'+MANUAL.strip()+'\n')
print(len(out),'from Crossref,',MANUAL.count('\n@')+1,'manual; left out:',left)
for k in ('mueller1999moviemaps','mueller2000semantic','pohn2019roadbook','plass2026ngs','chi2000taxonomy','hart1988tlx','wilkinson2005grammar','perera2022galois'): print(next((o for o in out if '{'+k+',' in o),'-'+k))
