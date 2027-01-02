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
def ta():
    js=g("https://www.tata.com/etc.clientlibs/tata/clientlibs/job-listing-new.min.js").text; i=js.find('let model = {'); yield re.sub(r"\s+"," ",js[i:i+2500]); yield from near(js,r"model\.url|start=|&count",500,900,4)
    for q in ("searchMode=search&start=1&count=10","start=1&count=10","start=1&count=10&searchTerm=&searchField=&searchMode=","searchTerm=&searchField=title&searchMode=filter&start=1&count=10&sort=Date"):
        r=g("https://www.tata.com/bin/tata/jobPostingsFilterServlet?"+q); yield q,r.status_code,r.text[:900]
show("tata",ta)
def asm():
    from scrappy.sitesscrap import sitemap
    u=sitemap("https://www.asml.com/en/job_posting-sitemap.xml"); yield len(u),u[::120]
show("asml",asm)
def lv():
    p=g("https://www.lvmh.com/en/join-us/our-job-offers").text
    for src in list(dict.fromkeys(re.findall(r'src="([^"]+\.js[^"]*)"',p))):
        t=g(requests.compat.urljoin("https://www.lvmh.com/",src)).text
        for x in near(t,r'"PRD[-_]|"PROD[-_]|timestamp-desc|_offers|offers-',150,500,2): yield src[-30:],x
    yield allowed("https://www.lvmh.com/api/search")
    for ix in ("PRD-en-us-timestamp-desc","PRD-en-timestamp-desc","PRD-en-us","PRD-en"):
        r=S.post("https://www.lvmh.com/api/search",json={"queries":[{"indexName":ix,"params":{"hitsPerPage":2,"page":0,"query":"","filters":"category:job"}}]},timeout=40); yield ix,r.status_code,r.text[:1200]
show("lvmh",lv)
def xi():
    base="https://xiaomi.jobs.f.mioffice.cn"; S.get(base+"/global")
    for path in ("global","index","campus"):
        h={"website-path":path,"accept-language":"en-US","portal-channel":"saas-career","portal-platform":"pc"}; t=S.post(base+"/api/v1/csrf/token",json={"portal_entrance":1},headers=h).json()["data"]["token"]
        r=S.post(base+"/api/v1/search/job/posts",headers={**h,"x-csrf-token":t},json={"keyword":"","limit":2,"offset":0,"job_category_id_list":[],"tag_id_list":[],"location_code_list":[],"subject_id_list":[],"recruitment_id_list":[],"portal_type":6,"job_function_id_list":[],"portal_entrance":1}); yield path,r.status_code,r.text[:500]
show("xiaomi",xi)
def etsy():
    r=g("https://careers.etsy.com/jobs/staff-design-program-manager-brooklyn-new-york-united-states-5ec4eaf8-b237-4eaa-8ce8-0acf5ff768f4"); yield r.status_code,len(r.text),dict(list(r.headers.items())[:12])
show("etsy",etsy)
