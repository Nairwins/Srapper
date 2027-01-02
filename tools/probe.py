import re,sys,json
import requests
sys.path.insert(0,'.')
from scrappy.sitesscrap import allowed
UA={"User-Agent":"Srapper/1.0 (+https://github.com/Nairwins/Srapper)"}
S=requests.Session(); S.headers.update(UA)
def g(u,**k): return S.get(u,timeout=60,**k)
def show(n,f):
    print("#####",n)
    try:
        for x in f(): print("   ",str(x)[:2600])
    except Exception as e: print("    ERR",type(e).__name__,str(e)[:200])
    sys.stdout.flush()
def near(t,p,a=300,b=900,n=3): return [re.sub(r"\s+"," ",t[max(0,m.start()-a):m.start()+b]) for m in list(re.finditer(p,t))[:n]]
def sp():
    p=g("https://www.lifeatspotify.com/jobs").text; m=re.search(r'__NEXT_DATA__"[^>]*>(.*?)</script>',p,re.S); yield m and m[1][:1200]
    js=re.search(r'src="(/_next/static/chunks/pages/jobs-[^"]+)"',p)[1]; t=g("https://www.lifeatspotify.com"+js).text; yield from near(t,r"job/search|animal/v1|/api",300,700)
    for src in re.findall(r'src="(/_next/static/[^"]+)"',p):
        t=g("https://www.lifeatspotify.com"+src).text
        for x in near(t,r"job/search",300,500,2): yield src,x
    for u in ("https://api.lifeatspotify.com/wp-json/animal/v1/job/search?q=&l=&c=&j=","https://api.lifeatspotify.com/wp-json/animal/v1/job/all","https://api.lifeatspotify.com/wp-json/animal/v1/","https://www.lifeatspotify.com/sitemap.xml"): r=g(u); yield u,r.status_code,r.text[:500]
show("spotify",sp)
def rr():
    p=g("https://careers.rolls-royce.com/en/jobs").text
    for src in re.findall(r'src="(/en/javascripts/[^"]+)"',p):
        t=g("https://careers.rolls-royce.com"+src).text
        for x in near(t,r"search-results|connectid|gettoken",200,900,2): yield src[:60],x
    yield near(p,r"solr|data-source|siteurl|sc_itemid",50,400,4)
show("rolls",rr)
def inf():
    p=g("https://digitalcareers.infosys.com/infosys/global-careers").text
    for src in re.findall(r'src="([^"]+index\.production[^"]+)"',p):
        t=g(src).text; yield from near(t,r"apiKey|collection|typesense",300,700,3)
    yield near(p,r"apiKey|typesense",200,700,2); yield re.findall(r'href="([^"]*(?:job|career)[^"]*)"',p)[:12]
show("infosys",inf)
def xi():
    base="https://xiaomi.jobs.f.mioffice.cn"; r=g(base+"/global"); p=r.text; yield r.cookies.get_dict(), near(p,r"portal_type|website_path|portalType|website_id",100,500,3)
    c=S.post(base+"/api/v1/csrf/token",json={"portal_entrance":1},headers={"website-path":"global"},timeout=40); yield c.status_code,c.text[:300]
    from scrappy import feishuscrap; import inspect; yield [l for l in inspect.getsource(feishuscrap).splitlines() if "http" in l or "post(" in l]
show("xiaomi",xi)
def lv():
    p=g("https://www.lvmh.com/en/join-us/our-job-offers").text; yield len(set(re.findall(r'/join-us/our-job-offers/([\w-]{6,})',p))),list(set(re.findall(r'/join-us/our-job-offers/([\w-]{6,})',p)))[:4]
    yield from near(p,r'algolia|PRD-en|atsId',200,700,3)
    for src in list(dict.fromkeys(re.findall(r'src="([^"]+\.js[^"]*)"',p)))[:34]:
        t=g(requests.compat.urljoin("https://www.lvmh.com/",src)).text
        for x in near(t,r'proxyApi|/api/search"|/api/search`|/api/search\'',300,700,1): yield src[-40:],x
show("lvmh",lv)
def md():
    p=g("https://careers.mediatek.com/en/jobs").text
    for src in list(dict.fromkeys(re.findall(r'src="(/_next/[^"]+\.js)',p))):
        t=g("https://careers.mediatek.com"+src).text
        for x in near(t,r"strapi/|/api/job|jobOpening|getJobs",300,600,2): yield src[-40:],x
show("mediatek",md)
def ta():
    js=g("https://www.tata.com/etc.clientlibs/tata/clientlibs/job-listing-new.min.js").text; yield from near(js,r"jobPostingsFilterServlet|jobPostingsCountServlet",900,900,3)
show("tata",ta)
def sm():
    p=g("https://careers.segulatechnologies.com/en").text; yield len(p)
    for u in ("https://jobs.siemens.com/robots.txt","https://careers.walmart.com/robots.txt"): yield g(u).text[:700]
    w=g("https://careers.walmart.com/us/en/jobs/R-2655938").text; m=re.search(r'__NEXT_DATA__"?[^>]*>(.*?)</script>',w,re.S); d=json.loads(m[1])["props"]["pageProps"]; yield list(d),{k:str(v)[:90] for k,v in d["jobDetails"].items()}
show("misc",sm)
