# AI_CONTEXT - read this first, then open ONLY the files you need

Scraper of public ATS job boards + a search API. No AI anywhere. Output: gzipped JSON chunks in `output/`, committed to git.

## Flow
data/<platform>.json (tenants) -> scrap.py -> scrappy/<platform>scrap.py -> output/chunk_NNNN.json.gz -> main.py (API on Vercel, https://srapper-bay.vercel.app)

## Job record (the description itself is NOT saved)
{company (board token), title, url, date (days ago: int, "30+" or missing), seniority: intern|junior|mid|senior, remote: bool (fully remote), remote_type?: remote|hybrid, locations: [{country: ISO2, city?} or {city: raw text} when no single country], keywords?: [str]}
`remote`, `locations` and `keywords` can be missing.
`keywords`: skills found in title + description by scrappy/codes/keywords.py with skills.db (table skills(name, canonical, exact)). Saved by ashby, greenhouse, lever, personio, recruitee, workable; and after listing, newest first, within TIME_LIMIT: workday, bamboohr, paylocity, smartrecruiters, rippling, breezy. The same two files live in the resume project (searchy/): change both. seniority comes from the TITLE only (scrappy/codes/exp.py; personio also uses its own fields).

## Files
| path | what |
|---|---|
| scrap.py | runs scrapers (`SCRAPER`, `SOURCE`, `MAX_WORKERS`, `CHUNK_JOB_CAP` at the top), merges per company, dedupes by url, gzips chunks |
| scrappy/{ash,bamboo,green,lever,personio,recruit,worka,workd}scrap.py | one per platform: `load_tenants(file)`, `fetch_jobs(tenant_info, offset)` -> {jobs, total, error, error_type, done, next_offset}, `_parse_job` builds the record |
| scrappy/{paylocity,smart,team,rippling,breezy,pinpoint}scrap.py + boards.py | newer platforms, NOT yet verified live: their response shapes are partly assumed |
| scrappy/codes/ | exp.py seniority, date.py days ago, remoty.py remote flag, geoloc.py + locations.json locations |
| scrappy/codes/geoiso.py + worldcities.csv | scrap.py rewrites every job's locations to ISO2 codes before saving a chunk (no guess when ambiguous); a region (Europe, EU, EMEA, Asia, APAC, North/South/Latin America, Africa, Middle East) becomes every country in it (regions.py) |
| location_identity.py, country_reference.json | offline country matching, used by scraper and API |
| main.py | API, stdlib only, loads every chunk in memory. Params: keywords, q (required without keywords), company, seniority (alias exp), country (ISO2 list), remote_type (remote,hybrid), remote, days, amount (max 100), offset. Filters strictly. `keywords` keeps jobs with >=1 match (title or saved keywords), most matches first; else `q` only RANKS title + company |
| scrappy/{jobvite,jazzhr,join,polymer,hrmos,ycombinator,indies}scrap.py | parsers checked against saved sample pages, never run live; jobvite, jazzhr, join, polymer, hrmos, ycombinator IDs are guessed from company names |
| dedupe.py | removes repeated jobs (same link, or same company, title and locations); run by the workflow before the data commit |
| data/ | tenant lists. ashby, bamboohr, greenhouse, lever, personio, recruitee, workable, workday .json and paylocity.yml are used; smartrecruiters, teamtailor, rippling, breezy, pinpoint .json are IDs GUESSED from atses/ names (health/boards_health.py removes dead ones); icims.json, tenants.json have no scraper |
| atses/ | company NAMES of platforms with no scraper yet, not read by any code |
| health/ | `<platform>_health.py` removes tenants confirmed dead (404) |
| scripts/index.html | browser page that reads the chunks |
| test_*.py | offline unit tests; test.py calls the live API |

## Platform notes
- Workday is paged (20 per call, at most 2000 jobs per site), tenants are "tenant|wd|site". The others return a whole board in one call.
- Greenhouse `date` comes from `updated_at`.

## Run
`pip install -r requirements.txt`; delete `output/` (new chunks are numbered after old ones); `python scrap.py`.
Tests: `python -m unittest -v test_company_filter test_country_filter test_global_geography test_keywords test_geoiso test_filters`
Manual run on GitHub: Actions -> Daily job scraping -> Run workflow.

## Automation (.github/workflows)
- scrape.yml: one job per scraper group, then a commit job that merges the chunks. Daily 02:00 UTC, and on push to main touching scrap.py, scrappy/**, location_identity.py or country_reference.json. Runs the tests, deletes output/, scrapes, then REPLACES the previous "Update job data" commit (force-with-lease), so history keeps no old job data.
- health.yml: monthly, commits the cleaned data/ files.
The bot force-pushes main: fetch and reset before working, never push from a stale clone.

## Later (remind the owner)
- Confirm BambooHR's locationType codes (assumed 0 on-site, 1 remote, 2 hybrid) on real postings.
- Greenhouse `date` uses `updated_at`, so the days filter sees edited old jobs as new: try `first_published`.
- scripts/index.html still treats locations as a string: the location box breaks on the real list.
- Review keyword extraction for job descriptions (Personio 70% missing, Recruitee 17%).

## Rules
Keep this file short and update it when the record, the API or the layout changes.
