import re,sys,json,collections
from concurrent.futures import ThreadPoolExecutor
import requests
sys.path.insert(0,'.')
from scrappy.sitesscrap import allowed, sitemap
UA={"User-Agent":"Srapper/1.0 (+https://github.com/Nairwins/Srapper)"}
P="""ibm https://www.ibm.com/careers/search
tesla https://www.tesla.com/careers/search
amd https://careers.amd.com/careers-home/jobs https://careers.amd.com/api/jobs?page=1
axa https://careers.axa.com/careers-home/jobs https://careers.axa.com/api/jobs?page=1
cognizant https://careers.cognizant.com/global-en/jobs/
xai https://boards-api.greenhouse.io/v1/boards/xai/jobs https://x.ai/careers/open-roles
spotify https://api.lever.co/v0/postings/spotify?mode=json&limit=2 https://www.lifeatspotify.com/jobs https://api.lifeatspotify.com/wp-json/animal/v1/job/search
atlassian https://www.atlassian.com/endpoint/careers/listings https://www.atlassian.com/company/careers/all-jobs
sap https://jobs.sap.com/search/
lear https://jobs.lear.com/search/
unity https://boards-api.greenhouse.io/v1/boards/unity3d/jobs https://unity.com/careers/positions
disney https://www.disneycareers.com/en/search-jobs https://jobs.disneycareers.com/search-jobs
unilever https://careers.unilever.com/en/search-jobs
heineken https://careers.theheinekencompany.com/ https://careers.theheinekencompany.com/search/
danone https://careers.danone.com/en-global/jobs.html
stellantis https://careers.stellantis.com/job-search-results/ https://careers.stellantis.com/
walmart https://careers.walmart.com/us/en/home https://careers.walmart.com/results
audi https://careers.audi.com/desktop.html https://www.audi.com/en/career.html
enel https://jobs.enel.com/en_US/careers/JobOpenings
lenovo https://jobs.lenovo.com/en_US/careers/SearchJobs
ea https://jobs.ea.com/en_US/careers
siemens https://jobs.siemens.com/en_US/externaljobs/SearchJobs
novartis https://www.novartis.com/careers/career-search
pfizer https://www.pfizer.com/about/careers/search-results
jnj https://www.careers.jnj.com/en/jobs/
asml https://www.asml.com/en/careers/find-your-job
zenimax https://jobs.zenimax.com/jobs
segula https://careers.segulatechnologies.com/offres-demplois/ https://careers.segulatechnologies.com/
xiaomi https://xiaomi.jobs.f.mioffice.cn/global
tata https://www.tata.com/careers/jobs/joblisting
rollsroyce https://careers.rolls-royce.com/en/jobs https://careers.rolls-royce.com/
cgi https://cgi.njoyn.com/ https://www.cgi.com/en/careers
dxc https://careers.dxc.com/job-search-results/
safran https://www.safran-group.com/jobs
lvmh https://www.lvmh.com/join-us/our-job-offers https://www.lvmh.com/en/join-us/our-job-offers
puma https://about.puma.com/en/careers/job-openings
shell https://www.shell.com/careers.html
sofrecom https://www.sofrecom.com/careers
infosys https://digitalcareers.infosys.com/infosys/global-careers
valve https://www.valvesoftware.com/en/jobs
fromsoft https://careers.fromsoftware.jp/en/openpositions.html
msi https://us.msi.com/about/career
pepsico https://www.pepsicojobs.com/main/jobs
mediatek https://careers.mediatek.com/en/jobs
visa https://api.smartrecruiters.com/v1/companies/Visa/postings?limit=2 https://corporate.visa.com/en/jobs/
intel https://jobs.intel.com/en/search-jobs https://intel.com/content/www/us/en/jobs/jobs-at-intel.html
samsung https://www.samsung.com/us/careers/ https://www.samsungcareers.com/
airbus https://www.airbus.com/en/careers https://www.airbus.com/en/careers/search-for-vacancies
renault https://www.renaultgroup.com/en/talents/ https://www.renaultgroup.com/en/careers/our-jobs-offers/
chanel https://www.chanel.com/us/careers/ https://careers.chanel.com/
broadcom https://www.broadcom.com/company/careers
redhat https://www.redhat.com/en/jobs
etsy https://careers.etsy.com/ https://careers.etsy.com/jobs/search
tencent https://careers.tencent.com/tencentcareer/api/post/Query?pageIndex=1&pageSize=10&language=en&area=us https://careers.tencent.com/en-us/search.html
logitech https://www.logitech.com/en-us/careers.html https://jobs.logitech.com/
razer https://www.razer.com/careers https://careers.razer.com/
medtronic https://jobs.medtronic.com/ https://www.medtronic.com/en-us/our-company/careers.html
3m https://www.3m.com/3M/en_US/careers-us/ https://careers.3m.com/
workday https://www.workday.com/en-us/company/careers/open-positions.html
sonyjobs https://www.sonyjobs.com/jobs.html
sofrecom2 https://orange.jobs/gb/en/search-results"""
ATS=re.compile(r"[\w.-]*(?:myworkdayjobs|myworkdaysite|greenhouse|lever\.co|ashbyhq|smartrecruiters|icims|jibecdn|jibe|phenompeople|phenom|successfactors|jobs2web|avature|eightfold|talentbrew|tbcdn|radancy|runmytests|taleo|oraclecloud|workable|teamtailor|algolia|cornerstone|csod|njoyn|attrax|clinch|jobvite|recruitee|personio|brassring|kenexa|talentsoft|beesite|digitalrecruiters|symphonytalent|workforcenow|mokahr|feishu|mioffice|paradox|hr\.cloud\.sap|coveo|talemetry|happydance|appcast|pageup|cegid|findly)[\w.-]*",re.I)
JOB=re.compile(r"/(?:job|jobs|vacanc\w*|position\w*|offre\w*|opportunit\w*|career\w*/[^/]+/)\S*\d{3,}",re.I)
def one(line):
    n,*us=line.split(); out=[f"##### {n}"]
    for u in us:
        try: ok=allowed(u)
        except Exception as e: ok=type(e).__name__
        if ok is False: out.append(f"  {u} ROBOTS SAY NO"); continue
        try:
            r=requests.get(u,headers=UA,timeout=40); t=r.text
            title=re.search(r"<title[^>]*>(.*?)</title>",t,re.S|re.I)
            out.append(f"  {u} -> {r.status_code} {r.url[:110]} {len(t)} '{(title[1].strip()[:70] if title else t[:160])!r}' robots {ok}")
            out.append("    ats "+str(collections.Counter(x.lower() for x in ATS.findall(t)).most_common(8))+" ld "+str(t.count('JobPosting')))
            links=[l for l in re.findall(r'href="([^"]+)"',t) if JOB.search(l)]; out.append(f"    job links {len(links)} {links[:2]}")
        except Exception as e: out.append(f"  {u} {type(e).__name__} {str(e)[:120]}")
    root=re.match(r"https?://[^/]+",us[-1] if 'api' in us[0] and len(us)>1 else us[0])[0]
    try:
        rb=requests.get(root+"/robots.txt",headers=UA,timeout=30); maps=re.findall(r"(?im)^sitemap:\s*(\S+)",rb.text) or [root+"/sitemap.xml"]
        for m in maps[:3]:
            try:
                s=sitemap(m); j=[x for x in s if JOB.search(x)]; out.append(f"    sitemap {m} urls {len(s)} jobs {len(j)} {j[:2]}")
            except Exception as e: out.append(f"    sitemap {m} {type(e).__name__} {str(e)[:80]}")
    except Exception as e: out.append(f"    robots {type(e).__name__}")
    return "\n".join(out)
with ThreadPoolExecutor(12) as p:
    for x in p.map(one,P.splitlines()): print(x,flush=True)
