import re,sys,json
import requests
sys.path.insert(0,'.')
from scrappy.sitesscrap import allowed
UA={"User-Agent":"Srapper/1.0 (+https://github.com/Nairwins/Srapper)"}
def g(u,**k): return requests.get(u,headers=UA,timeout=60,**k).text
def around(t,p,a=200,b=900,n=1):
    return [re.sub(r"\s+"," ",t[max(0,m.start()-a):m.start()+b]) for m in list(re.finditer(p,t))[:n]]
def show(n,f):
    print("#####",n)
    try:
        for x in f(): print("   ",str(x)[:3000])
    except Exception as e: print("    ERR",type(e).__name__,str(e)[:200])
    sys.stdout.flush()
t={}
show("stellantis",lambda:around(g("https://careers.stellantis.com/job-search-results/"),r"jobsapi-google",1200,1200))
show("dxc",lambda:around(g("https://careers.dxc.com/job-search-results/"),r"jobsapi-internal",1200,1200))
def at():
    p=g("https://www.atlassian.com/company/careers/all-jobs"); yield len(p); yield from around(p,r"/company/careers/details/29946",1500,1500,2); yield from around(p,r'"overview"|"responsibilities"',800,1500,1)
    d=g("https://www.atlassian.com/company/careers/details/29946"); yield from around(d,"29946",600,1500,4)
show("atlassian",at)
def wm():
    p=g("https://careers.walmart.com/us/en/jobs/R-1075582"); yield [x[:200] for x in re.findall(r"<script[^>]*>(.{0,300})",p,re.S) if "R-1075582" in x or "__NEXT" in x or "self.__next" in x][:3]; yield from around(p,"R-1075582",700,1500,6)
show("walmart",wm)
def asm():
    p=g("https://www.asml.com/en/careers/find-your-job/customer-support-engineer-scanner---j00276930"); yield from around(p,"<h1",100,3500)
    l=g("https://www.asml.com/en/careers/find-your-job"); yield from around(l,"find-your-job/",500,1500,3); yield sorted(set(re.findall(r'https?://[^"\' ]*(?:search|api|algolia|coveo|sitecore)[^"\' ]*',l)))[:20]
show("asml",asm)
def dan():
    p=g("https://careers.danone.com/en-global/jobs.html"); yield from around(p,r"documentation-officer|/en-global/jobs/[a-z]",900,1800,1); yield re.findall(r'data-[\w-]+="[^"]{1,160}"',p)[:60]; yield re.findall(r'href="([^"]*(?:page|offset|start)=[^"]*)"',p)[:5]
    l=re.search(r'href="(/en-global/jobs/[^"]+-en-us\.html)"',p); q=g("https://careers.danone.com"+l[1]); yield "ld" in q and around(q,"JobPosting",100,1200); yield from around(q,"<h1",50,1800)
show("danone",dan)
def hei():
    p=g("https://careers.theheinekencompany.com/job/heineken-mexico/mexico/payment-analyst-1"); yield allowed("https://careers.theheinekencompany.com/job-listing"),allowed("https://careers.theheinekencompany.com/search-result?q="); yield around(p,"JobPosting",50,1200); yield from around(p,"<h1",50,1500)
    yield g("https://careers.theheinekencompany.com/robots.txt")[:1500]; q=g("https://careers.theheinekencompany.com/job-listing"); yield len(q),len(re.findall(r'href="/job/',q)); yield re.findall(r'href="([^"]*page=[^"]*)"',q)[:5]
show("heineken",hei)
def rr():
    for u in ("https://careers.rolls-royce.com/en/site-services/search-results","https://careers.rolls-royce.com/site-services/search-results"): yield allowed(u),u
    p=g("https://careers.rolls-royce.com/en/jobs"); yield from around(p,r"job-search|search-results",200,1500,2)
    j=re.search(r'src="(/en/javascripts/solr-search-custom[^"]+)"',p); yield g("https://careers.rolls-royce.com"+j[1])[:3000]
show("rolls",rr)
def fs():
    p=g("https://careers.fromsoftware.jp/en/openpositions.html"); i=p.find("<body"); yield re.sub(r"\s+"," ",p[i:])[:3000]
show("fromsoft",fs)
def lv():
    p=g("https://www.lvmh.com/en/join-us/our-job-offers"); yield [x for x in re.findall(r'"(?:appId|apiKey|indexName|applicationId|searchApiKey)[^}]{0,200}',p)][:5]; yield from around(p,r"objectID|jobTitle|contractType",1000,2000,1)
show("lvmh",lv)
def md():
    p=g("https://careers.mediatek.com/en/jobs"); yield from around(p,r"jobId|job_id|jobNo|JobNo",800,1800,1); yield re.findall(r'href="(/en/jobs/[^"]+)"',p)[:5]
show("mediatek",md)
def si():
    for u in ("https://jobs.siemens.com/en_US/externaljobs/SearchJobs/?folderRecordsPerPage=100&folderOffset=100","https://jobs.ea.com/en_US/careers/SearchJobs/?jobRecordsPerPage=100&jobOffset=100","https://jobs.lenovo.com/en_US/careers/SearchJobs/?jobRecordsPerPage=100&jobOffset=100","https://jobs.enel.com/en_US/careers/JobOpenings/?jobRecordsPerPage=100&jobOffset=0"):
        p=g(u); l=re.findall(r'<h3.{0,400}?href="([^"]*JobDetail/[^"]+)"',p,re.S); yield u[:45],allowed(u),len(p),len(l),len(set(l)); yield re.sub(r"<[^>]+>"," ",around(p,r"[Rr]esults?\b.{0,40}\d|\d+.{0,10}[Rr]esults",100,300,1).__str__())[:400]
        yield around(p,"article--result",50,2600,1)
    d=g("https://jobs.siemens.com/en_US/externaljobs/JobDetail/533932"); yield from around(d,"article__content__view__field",50,2800,1)
show("avature",si)
print(allowed("https://careers.tencent.com/tencentcareer/api/post/Query"),g("https://careers.tencent.com/robots.txt")[:300]); print(allowed("https://www-api.ibm.com/search/api/v2"),g("https://www-api.ibm.com/robots.txt")[:200])
for u in ("https://www.tata.com/bin/tata/jobPostingsFilterServlet?page=1","https://www.tata.com/bin/tata/jobPostingsCountServlet?"): show(u,lambda:(allowed(u),g(u)[:1200]))
