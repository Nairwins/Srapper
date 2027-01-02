# AI_CONTEXT - read this first, then open ONLY the files you need

Scraper of public ATS job boards + a search API. No AI anywhere. Output: gzipped JSON chunks in `output/`, committed to git.

## Flow
data/<platform>.json (tenants) -> scrap.py -> scrappy/<platform>scrap.py -> output/chunk_NNNN.json.gz -> dedupe.py (repeats out, builds output/index_NN.db) -> main.py (API on Vercel, https://srapper-bay.vercel.app)

## Job record (the description itself is NOT saved)
{company (board token, or the real name on newer platforms; never with a comma, the API splits there), title, url, date (days ago: int, "30+" or missing), seniority: intern|junior|mid|senior, remote: bool (fully remote), remote_type?: remote|hybrid, locations: [{country: ISO2, city?} or {city: raw text} when no single country], keywords?: [str]}
`remote`, `locations` and `keywords` can be missing.
`keywords`: skills found in title + description by scrappy/codes/keywords.py with skills.db (table skills(name, canonical, exact)). Listings without a description get it after listing, newest first, within the module's TIME_LIMIT (`add_descriptions`); jobs left over keep only their title's skills. languages.txt adds other languages and everyday jobs, always saved as the ENGLISH keyword ("Verkäufer", "销售" -> sales); it is skipped for English texts that already have 3 keywords, and its last part only counts when nothing else is found. `listed()` = skills.db only (title index), `extract()` = both. dedupe.py gives jobs without keywords those of their title and leaves out jobs that still have none. The same three files live in the resume project (searchy/): change all copies. seniority comes from the TITLE only (scrappy/codes/exp.py; personio also uses its own fields).

## Files
| path | what |
|---|---|
| scrap.py | runs scrapers (`SCRAPER`, `SOURCE`, `MAX_WORKERS`, `CHUNK_JOB_CAP` at the top), merges per company, dedupes by url, gzips chunks |
| scrappy/{ash,bamboo,green,lever,personio,recruit,worka,workd}scrap.py | one per platform: `load_tenants(file)`, `fetch_jobs(tenant_info, offset)` -> {jobs, total, error, error_type, done, next_offset}, `_parse_job` builds the record |
| scrappy/boards.py, net.py | shared helpers of every scraper; net.py is the only HTTP client: honest User-Agent, a pace per site (`RATE`), retries, leaves a site alone when it keeps refusing. Never disguise it or work around a bot challenge |
| scrappy/*scrap.py | 65+ platforms, listed in `SCRAPERS` in scrap.py and grouped in scrape.yml; each was tried live. named.py, sites.py = helpers of some. sitesscrap.py reads company career sites from sitemaps (data/sites.json; optional "rate" = requests a second for sites that answer 429), giantscrap.py has one function per company with its own feed, avaturescrap.py reads Avature portals (data/avature.json). A feishu.json tenant may be a whole host (Xiaomi) |
| scrappy/codes/ | exp.py seniority, date.py days ago, remoty.py remote flag, geoloc.py + locations.json locations |
| scrappy/codes/geoiso.py + worldcities.csv | scrap.py rewrites every job's locations to ISO2 codes before saving a chunk (no guess when ambiguous); a region (Europe, EU, EMEA, Asia, APAC, North/South/Latin America, Africa, Middle East) becomes every country in it (regions.py) |
| location_identity.py, country_reference.json | offline country matching, used by scraper and API |
| main.py | API, stdlib only, searches the index (jobindex.py); loads every chunk in memory only when no index matches them. Params: keywords, q (required without keywords), company, seniority (alias exp), country (ISO2 list), remote_type (remote,hybrid), remote, days, amount (max 100), offset. Filters strictly. `keywords` keeps jobs with >=1 match (title or saved keywords), most matches first; else `q` only RANKS title + company |
| tools/ | livetest.py (try scrapers on real sites: push a lab/* branch with tools/livetest.json), import_lists.py EXT_DIR DATA_DIR OUTPUT_DIR (merge public company lists), run_group.py (scrapers of a group side by side), fill_groups.py (daily run: failed groups) |
| scrappy/reuse.py | which descriptions need no reading: same link as in the last update, or same company + title posted within 2 days (or both "30+"); 1 in 14 is read again each day. dedupe.py writes output/updated.txt for it |
| THIRD_PARTY_NOTICES.md | credits for the imported company lists; keep it, their licences ask for it |
| dedupe.py | removes repeated jobs (same link, or same company, title and locations) and writes the search index; run by the workflow before the data commit, change no chunk after it |
| jobindex.py | the index: sqlite files with compressed bitmaps; bump VERSION when its format changes |
| data/ | company lists. Entry forms: "slug", "slug|Name", "id|...|Name", workday "tenant|wd|site", lever "slug|eu". icims.json has no scraper (unreachable from GitHub), tenants.json neither |
| atses/ | company NAMES of platforms with no scraper yet, not read by any code |
| health/ | `<platform>_health.py` removes tenants confirmed dead (404) |
| scripts/index.html | browser page that reads the chunks |
| test_*.py | offline unit tests; test.py calls the live API |

## Deployment
vercel.json turns on Vercel's large functions (beta, up to 5 GB): without it a deployment fails once output/ is somewhere between 150 and 190 MB (the 3.1M jobs of January 2027 are 258 MB). To test a size, push a branch and look at its Vercel status.

## Platform notes
- Workday: 20 per call; over 2000 jobs a board is read again by filter. Clusters wd1, wd3, wd5, wd103 show GitHub a bot challenge and are not called; wd5xx, wd115, wd116 take one request in 12 s and give partial results.
- Workable refuses after about 500 boards a day: data/workable_first.json puts the biggest first.
- Not expanded because of robots.txt: smartrecruiters, breezy. Left out for it: Paycor, Paycom, UKG, rexx.
- Eightfold, all boards together: 2.5 requests a second. The others return a whole board in one call or few.
- Greenhouse `date` comes from `updated_at`.

## Run
`pip install -r requirements.txt`; delete `output/` (new chunks are numbered after old ones); `python scrap.py`.
Tests: `python -m unittest -v test_company_filter test_country_filter test_global_geography test_keywords test_geoiso test_filters test_dedupe test_jobindex test_reuse test_languages`
Manual run on GitHub: Actions -> Daily job scraping -> Run workflow.

## Automation (.github/workflows)
- scrape.yml: one job per scraper group, then a commit job that merges the chunks. Daily 02:00 UTC, and on push to main touching scrap.py, scrappy/**, location_identity.py or country_reference.json. Runs the tests, deletes output/, scrapes, fills failed groups from their last good run (artifacts, 7 days), then REPLACES the previous "Update job data" commit (force-with-lease), so history keeps no old job data.
- health.yml: monthly, one job per platform group, commits the cleaned data/ files. Only a clear "no such board" removes a company.
- livetest.yml: on lab/* branches, publishes nothing.
The bot force-pushes main: fetch and reset before working, never push from a stale clone.

## Later (remind the owner)
- Confirm BambooHR's locationType codes (assumed 0 on-site, 1 remote, 2 hybrid) on real postings.
- Greenhouse `date` uses `updated_at`, so the days filter sees edited old jobs as new: try `first_published`.
- scripts/index.html still treats locations as a string: the location box breaks on the real list.
- languages.txt: Greek, Finnish, Norwegian, Danish, Arabic and Hebrew are thin.

## Rules
Keep this file short and update it when the record, the API or the layout changes.
