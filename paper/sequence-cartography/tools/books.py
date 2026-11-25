import json,sys,time,urllib.parse,urllib.request
out={}
for l in open('books2.tsv'):
    k,t,a=l.rstrip('\n').split('\t')
    for q in ({'title':t,'author':a},{'q':f'{t} {a}'}):
        try:
            r=json.load(urllib.request.urlopen('https://openlibrary.org/search.json?'+urllib.parse.urlencode({**q,'limit':3,'fields':'title,subtitle,author_name,first_publish_year,publisher,isbn,key'}),timeout=40))
        except Exception as e: r={'docs':[]}
        if r['docs']: break
    d=(r['docs'] or [{}])[0]; out[k]={'title':d.get('title'),'subtitle':d.get('subtitle'),'author':d.get('author_name'),'year':d.get('first_publish_year'),'publisher':(d.get('publisher') or [])[:4],'isbn':(d.get('isbn') or [])[:1],'key':d.get('key')}
    print(k,'|',d.get('title'),'|',d.get('author_name'),d.get('first_publish_year'),(d.get('publisher') or [])[:2]); time.sleep(.4)
json.dump(out,open('books2.json','w'),indent=1,ensure_ascii=False)
