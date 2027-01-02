import re,sys,json
from concurrent.futures import ThreadPoolExecutor
import requests
sys.path.insert(0,'.')
from scrappy.sitesscrap import allowed, sitemap, posting
UA={"User-Agent":"Srapper/1.0 (+https://github.com/Nairwins/Srapper)"}
def g(u,**k): return requests.get(u,headers=UA,timeout=60,**k)
S={"cognizant":("https://careers.cognizant.com/sitemap.xml",r"/global-en/jobs/(\d+)/"),"atlassian":("https://www.atlassian.com/sitemap.xml",r"/company/careers/details/(\d+)$"),
"sap":("https://jobs.sap.com/sitemap.xml",r"/en/jobs/(\d+)/"),"walmart":("https://careers.walmart.com/sitemap.xml",r"/us/en/jobs/"),"jnj":("https://www.careers.jnj.com/sitemap.xml",r"/en/jobs/(r-\d+)/"),
"asml":("https://www.asml.com/en/job_posting-sitemap.xml",r"---j\d+"),"puma":("https://about.puma.com/sitemap.xml",r"/en/jobs/"),"etsy":("https://careers.etsy.com/sitemap.xml",r"/jobs/.+-[0-9a-f]{12}$"),
"danone":("https://careers.danone.com/sitemap.xml",r"/jobs/"),"rolls":("https://careers.rolls-royce.com/sitemap.xml",r"job"),"segula":("https://careers.segulatechnologies.com/sitemap.xml",r"/en/"),"dxc":("https://careers.dxc.com/sitemap.xml","job"),
"lenovo":("https://jobs.lenovo.com/careers/sitemap_index.xml","."),"ea":("https://jobs.ea.com/careers/sitemap_index.xml","."),"enel":("https://jobs.enel.com/careers/sitemap_index.xml",".")}
def site(k):
    m,r=S[k]; out=[f"##### SITE {k}"]
    try:
        u=[x for x in sitemap(m) if re.search(r,x)]; ids={re.search(r,x)[1] if re.compile(r).groups else x for x in u}; out.append(f"  {len(u)} urls {len(ids)} jobs {u[:2]}")
        for x in (u[0],u[len(u)//2],u[-1]):
            p=g(x); d=posting(p.text); out.append(f"  {p.status_code} robots {allowed(x)} {x[:120]} len {len(p.text)}\n     posting {json.dumps({a:str(b)[:110] for a,b in d.items()},ensure_ascii=False)[:600] if d else None}")
            if not d: out.append("     text "+re.sub(r"\s+"," ",re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>"," ",p.text))[:500])
    except Exception as e: out.append(f"  {type(e).__name__} {str(e)[:150]}")
    return "\n".join(out)
H={"spotify":"https://www.lifeatspotify.com/jobs","stellantis":"https://careers.stellantis.com/job-search-results/","dxc":"https://careers.dxc.com/job-search-results/","infosys":"https://digitalcareers.infosys.com/infosys/global-careers","lvmh":"https://www.lvmh.com/en/join-us/our-job-offers","rolls":"https://careers.rolls-royce.com/en/jobs","mediatek":"https://careers.mediatek.com/en/jobs","tata":"https://www.tata.com/careers/jobs/joblisting","fromsoft":"https://careers.fromsoftware.jp/en/openpositions.html","ibm":"https://www.ibm.com/careers/search","heineken":"https://careers.theheinekencompany.com/","audi":"https://careers.audi.com/desktop.html","tencent":"https://careers.tencent.com/en-us/search.html","segula":"https://careers.segulatechnologies.com/en","renault":"https://www.renaultgroup.com/en/careers/","xiaomi":"https://xiaomi.jobs.f.mioffice.cn/global","shell":"https://www.shell.com/careers.html","broadcom":"https://www.broadcom.com/company/careers","cgi":"https://cgi.njoyn.com/corp/xweb/xweb.asp?NTKN=c&clid=21001&Page=joblisting"}
A=re.compile(r"""["'`(]((?:https?:)?(?://[\w.-]+)?/[\w./-]*(?:api|search|job|graphql|posting|vacanc|index)[\w./?=&%{}$-]*)["'`)]""",re.I)
def hidden(k):
    u=H[k]; out=[f"##### API {k}"]
    try:
        t=g(u).text; out.append("  page "+str(sorted({x for x in A.findall(t) if not re.search(r'\.(png|jpg|svg|css|woff|ico|webp)',x)},key=len)[:45])[:2600])
        src=[requests.compat.urljoin(u,x) for x in re.findall(r'<script[^>]+src="([^"]+)"',t)]; out.append(f"  scripts {len(src)}")
        hits=set()
        for s in src[:45]:
            if re.search(r"google|adobe|onetrust|cookie|jquery|gtm|facebook|linkedin|hotjar",s): continue
            try: js=g(s).text
            except Exception: continue
            for x in A.findall(js):
                if re.search(r"api|search|posting|graphql",x,re.I) and len(x)<160: hits.add(x)
        out.append("  js "+str(sorted(hits,key=len)[:60])[:3000])
    except Exception as e: out.append(f"  {type(e).__name__} {str(e)[:150]}")
    return "\n".join(out)
def ava(u):
    out=[f"##### AVATURE {u}"]
    try:
        t=g(u).text; i=re.search(r"JobDetail/",t); i=i.start() if i else 0
        out.append("  "+re.sub(r"\s+"," ",t[max(0,i-900):i+1800])); out.append("  pages "+str(re.findall(r'href="([^"]*(?:Offset|folderOffset|page)[^"]*)"',t)[:4])+" counts "+str(re.findall(r"(?i)[\d,.]+ ?(?:-|of|results|jobs)[^<]{0,40}",t)[:6]))
        l=re.search(r'href="([^"]*JobDetail/[^"]+)"',t)
        if l: p=g(l[1]).text; d=posting(p); out.append("  detail "+l[1]+" "+str({a:str(b)[:80] for a,b in d.items()} if d else re.sub(r"\s+"," ",p[p.find('article__content'):][:1500])))
    except Exception as e: out.append(f"  {type(e).__name__} {e}")
    return "\n".join(out)
with ThreadPoolExecutor(10) as p:
    for f,L in ((site,S),(hidden,H),(ava,["https://jobs.lenovo.com/en_US/careers/SearchJobs","https://jobs.ea.com/en_US/careers/SearchJobs","https://jobs.enel.com/en_US/careers/JobOpenings","https://jobs.siemens.com/en_US/externaljobs/SearchJobs"])):
        for x in p.map(f,L): print(x,flush=True)
def post(n,u,b,h={}):
    try:
        r=requests.post(u,json=b,headers={**UA,**h},timeout=40); print("##### POST",n,r.status_code,len(r.text),r.text[:900])
    except Exception as e: print("##### POST",n,e)
post("ibm","https://www-api.ibm.com/search/api/v2",{"appId":"careers","scopes":["careers2"],"query":{"bool":{"must":[]}},"size":2,"from":0,"sort":[{"_score":"desc"}],"lang":"zz","localeSelector":{},"sm":{"query":"","lang":"zz"},"_source":["_id","title","url","description","language","entitled","field_keyword_17","field_keyword_08","field_keyword_18","field_keyword_19","field_text_01","dcdate"]})
post("xiaomi","https://xiaomi.jobs.f.mioffice.cn/api/v1/search/job/posts",{"keyword":"","limit":2,"offset":0,"portal_type":6,"job_category_id_list":[],"location_code_list":[],"subject_id_list":[],"recruitment_id_list":[],"portal_entrance":1},{"website-path":"global","portal-channel":"saas-career","portal-platform":"pc"})
for n,u in (("spotify","https://api.lifeatspotify.com/wp-json/animal/v1/job/search?c=all"),("tencent","https://careers.tencent.com/tencentcareer/api/post/Query?timestamp=1&countryId=&cityId=&bgIds=&productId=&categoryId=&parentCategoryId=&attrId=&keyword=&pageIndex=1&pageSize=2&language=en-us&area=us"),("symphony","https://jobsapi-google.m-cloud.io/api/job/search?pageSize=2&offset=0&companyName=companies/dxc"),("mediatek","https://careers.mediatek.com/en/api/jobs")):
    try: r=g(u); print("##### GET",n,allowed(u),r.status_code,len(r.text),r.text[:700])
    except Exception as e: print("##### GET",n,str(e)[:200])
