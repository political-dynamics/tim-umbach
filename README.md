# Tim Umbach · Personal Website

A static personal website for Tim Umbach, a Hamburg-based data scientist
specialising in experimentation, causal inference, and product analytics.

The site is deployed from the `political-dynamics/tim-umbach` repository and has six pages:

- `index.html`: professional profile, experience, areas of expertise, and an
  interactive preview of the work examples.
- `contact.html`: public professional contact channels.
- `cv.html`: embedded English CV with English and German PDF downloads.
- `job-radar.html`: an interactive work sample that ranks Hamburg data roles
  against a local profile and shows either an employer-published salary range
  or a transparent estimate.
- `election-lab.html`: an interactive federal/state election-model showcase
  built from DAWUM polling data, with poll-only logit and economy-enriched
  probit specifications, coalition paths, and historical backtests.

- `amrum.html`: seasonal holiday-apartment price benchmarks with a map and source evidence.

## Election model snapshot

Refresh the Election Lab data from DAWUM's ODbL-licensed open JSON API:

```bash
python scripts/collect_election_models.py
```

The GitHub Pages workflow runs every day at 04:17 UTC. It calls the election
collector with `--discover-candidates` first; candidate evidence is refreshed
weekly within the shared ten-request daily Brave budget. The Job Radar refresh
then uses the remaining requests. Candidate
names are retained as curated fallbacks when Brave does not return a matching
source, so a search snippet can never silently invent or replace a person.

For an offline or reproducible run, download the API response once and pass it
to the collector:

```bash
python scripts/collect_election_models.py --input /path/to/dawum.json
```

The generated `data/election_models.json` is small enough for static hosting.
The poll-only specification weights recent polls by recency and square-root
sample size on the log-odds scale. The second specification adds a capped
economic-vote term based on real-GDP growth and the change in the BA
unemployment rate, then simulates on a latent-normal scale. Coalition formation
priors are explicit and separate from parliamentary-majority probabilities.
Completed contests are removed from the live selector automatically after
election day. This is a methodological portfolio project, not voting advice.

## Recommended architecture

Use official company career pages as the primary source, not scraped Google result pages. Google Custom Search JSON API is closed to new customers and is scheduled to be discontinued for existing customers on 1 January 2027. Direct search-result scraping is brittle, difficult to test, and can conflict with provider terms.

This prototype therefore uses:

1. Permitted official career pages and employer-run application systems. The watchlist includes Vattenfall, 1KOMMA5°, Hapag-Lloyd, HHLA, Maersk, Kühne+Nagel, DHL, Hermes, Picnic, and employers in consulting, research, retail, and technology.
2. Up to ten Brave Web Search API requests per UTC day, guarded individually before each request.
3. One daily refresh from Experimentation Jobs' public listing route. Its applications are opened through the employer link embedded in the posting.
4. One daily search through the community-documented BA Jobsuche endpoint, with at most ten vacancy detail requests.
5. The collector opens job-specific application pages and checks that they still describe the role. Closed postings, generic redirects, and passed application deadlines move to the archive. Without a stated deadline, a role expires after 60 days since its last confirmation.
6. Search and board results supply leads. Only an employer page check or a BA vacancy detail confirms availability. An outage preserves the last successful confirmation date.
7. Work-model labelling and seniority filters. Hamburg-area and remote roles are ranked by profile fit, with the work-mode evidence on each card.
8. A fully static HTML/CSS/JavaScript frontend that GitHub Pages can host.
   Results are grouped by company, mapped with Leaflet on OpenStreetMap tiles,
   clustered/spiderfied when locations overlap, and can be switched between
   current and archived roles. Cached employer-office coordinates require
   official-company or authoritative institutional evidence and are labelled as
   reference offices, not guaranteed vacancy worksites.

The Bundesagentur für Arbeit website is deliberately not scraped. Instead, the
collector uses the community-documented Jobsuche endpoint with the published
`jobboerse-jobsuche` client ID and retains a normal outbound link for manual BA
searches. This is not an official public BA API and may change without notice.

## Run locally

From this folder:

```bash
python -m http.server 8000 --bind 0.0.0.0
```

Because the project is running in a remote VM, open the VS Code **Ports** panel,
forward port `8000`, and use **Open in Browser** on the forwarded address. This
is more reliable than opening `index.html` directly because browser `fetch()`
does not load local JSON consistently from `file://` URLs on the Job Radar
page. Stop the preview with `Ctrl+C` in its terminal.

Try a live refresh of the official sources, Experimentation Jobs, BA, and the
daily Brave budget:

```bash
python scripts/collect_company_locations.py --discover-with-brave
python scripts/collect_jobs.py
```

`config/company_locations.json` contains evidence-backed Hamburg office choices
and their source URLs. `data/company_locations.json` caches the corresponding
Nominatim result, so scheduled runs never geocode an unchanged address again.
The optional Brave fallback handles at most one unresolved employer per run,
accepts only a configured official company domain, shares the same ten-request
daily limit as job and candidate discovery, and waits 30 days before retrying a
failed employer. Public Nominatim calls are sequential, identified, at least
1.1 seconds apart, and used only for new or changed verified addresses.

The initial repository setup may populate every rotation exactly once:

```bash
python scripts/collect_jobs.py --initialize-brave
```

This is an explicit one-time operation for a new installation. It records
`bootstrap_completed_at`, skips the query already used that day, and refuses
to run a second time. The scheduled workflow never passes this option.

The daily collector revisits previously confirmed listings alongside new candidates. The page shows the snapshot date, and each role records its last employer or BA check. The dashboard also enforces deadlines and expiry dates when a cached snapshot is loaded.

Locally, the collector reads the Brave key from
`../docu/brave_search_api_key`. It can alternatively read
`BRAVE_SEARCH_API_KEY` or the path in `BRAVE_SEARCH_API_KEY_FILE`. The key is
never copied into dashboard files or logs. `data/search_state.json` records the
UTC request count before each request is made, so repeated or interrupted runs
cannot exceed ten requests that day—even when requests fail.

## Tailoring

- `config/profile.json`: target roles, salary floor, experience, and weighted skills. It contains no address, phone number, email, or CV file.
- `config/sources.json`: allowlisted companies and link/location filters.
- `config/discovery.json`: ten-request Brave budget, query set, company watchlist, location rules, and industry exclusions.
- `config/company_locations.json`: official office-address evidence and geocoding policy settings.
- `data/seed_jobs.json`: dated archive used by the offline collector.
- `data/experimentation_jobs_cache.json`: 60-day cache of relevant niche-board listings.
- `data/ba_jobs_cache.json`: 60-day cache of relevant BA API listings.
- `data/company_locations.json`: cached employer-office coordinates and provenance.
- `scripts/collect_jobs.py`: scoring and salary logic.
- `scripts/collect_company_locations.py`: address discovery, validation, and cached geocoding.

The current profile was distilled from the locally supplied CV and public LinkedIn summary. Personal contact details are excluded from the dashboard data; the intentionally published CV PDFs live separately in `assets/`.

The broader watchlist includes Statista, New Work/XING, Freenet, Tchibo,
Maxingvest, EDEKA, Fielmann, OTTO, HELM AG, Publicis Groupe, Google, Adobe,
Airbus commercial roles, MOIA, FREE NOW, Hapag-Lloyd, HHLA,
Lufthansa Technik, Jungheinrich, DESY, NDR, ZEIT, SPIEGEL, Bertelsmann, RTL
Deutschland/Gruner + Jahr, Hamburg public service, Techniker Krankenkasse,
Eppendorf, and Berenberg. Bauer Media is explicitly excluded. Airbus Defence
and other weapons, military, gambling, betting, tobacco, and adult-industry
roles are blocked by company and keyword filters.

The direct-source watchlist also includes applike group, Hermes Germany, and
Körber. They were added for their fit with experimentation/product analytics,
e-commerce and logistics data, and applied industrial analytics respectively.

Engineering-titled roles are also excluded: any vacancy whose title contains
the standalone word `engineer` is removed before scoring. Mentions of engineers
inside an otherwise relevant analyst or scientist job description do not hide
that vacancy.

Generic scientist roles are qualified separately. A scientist title is retained
only when the title itself signals a relevant field such as data,
experimentation, causal inference, decision science, quantitative work, or
machine learning. This prevents laboratory and natural-science vacancies from
ranking through incidental matches such as Python or stakeholder management.

## Salary model

Employer ranges are passed through unchanged and marked `high` confidence. Otherwise the estimate begins with these annual gross anchors:

- Data Scientist, Hamburg, age 25–54: €6,432 × 12 = €77,184.
- Data Analyst, Hamburg: €6,447 × 12 = €77,364.

Estimates use role and seniority. Estimated bands span ±18% for roles with a direct benchmark and ±25% for other roles. Junior, mid-level, senior, staff, lead, and manager roles use different factors. Personal match scores affect ranking only. The site shows compensation in each role’s expandable details and in an optional comparison.

The optional Data Scientist comparison keeps the Entgeltatlas benchmark as its floor. It uses a higher median only when at least three comparable open Data Scientist vacancies publish ranges that support the increase. Employer ranges retain their original bounds.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover salary parsing, score direction, preservation of employer salary ranges, address extraction and cache behavior, and output schema/IDs.

## GitHub Pages

This repository is the standalone deployment of the personal website. The
included `.github/workflows/pages.yml` refreshes and deploys it without a
separate application server.

Choose **Settings → Pages → Source: GitHub Actions** and create the repository
Actions secret `BRAVE_SEARCH_API_KEY`. Then run the workflow manually. It runs
once daily at 04:17 UTC, commits the refreshed data and request-state files, and
deploys the result.

## Limits and safe use

- Review each site's terms and robots policy before increasing frequency or adding sources.
- Confirm that the selected Brave API plan permits storing normalized search results; Brave's plan terms vary on storage rights.
- Do not bypass authentication, CAPTCHAs, or rate limits.
- A role in the snapshot may have closed; always verify on the original career page.
- The match score is a deterministic heuristic, not a hiring probability.
- Saved jobs live only in browser `localStorage`.
- The public OpenStreetMap tile service is best-effort and intended for this
  site's modest interactive traffic; tiles are attributed and never bulk
  downloaded or preloaded.

## Amrum Price Lab

`amrum.html` compares the four Alte Schule apartments on `amrum.sh`, with
season switches, a Leaflet map, official calendar dates, published tariffs,
and transparent market estimates. It is a dated research snapshot, separate
from the daily Job Radar refresh.

The public Amrum host directory supplies the broad collection frame; Brave
Search supplies additional discovery and independent seasonal tariff sources.
The collector deduplicates apartment IDs and fits a building-balanced ridge
regression on every eligible island apartment (20–100 m²), using log floor area,
capacity, bedrooms and village. Alte Schule and its address are excluded.
Five building-held-out folds select regularization and report asking-price error
against a median baseline. Nearby examples are shown separately from the training
sample. The model, fitted coefficients, preprocessing, training IDs and validation
scores are included in the downloadable snapshot.

```bash
# Public read-only collection; caches must remain outside the published tree.
python scripts/discover_amrum.py --cache-dir /tmp/amrum-cache
python scripts/collect_amrum.py --offline-cache --cache-dir /tmp/amrum-cache
# Refresh the configured sources (only within the reviewed reference season):
python scripts/collect_amrum.py --refresh --cache-dir /tmp/amrum-cache
# Recalculate using the checked-in extracted observations, without network:
python scripts/collect_amrum.py
# Recheck downloaded main flat-page tables without refreshing portal observations:
python scripts/collect_amrum.py --target-html-dir /tmp/amrum-verified
python -m unittest discover -s tests -p 'test_amrum.py' -v
node --check assets/amrum.js
```

For a first collection, run `collect_amrum.py --refresh` after discovery to
fetch target tariffs and seasonal evidence as well. `--offline-cache` expects
those pages to already be cached. Keep the key assumption visible: undated
portal “heute ab” prices are treated as September 2026 shoulder-season proxies.
The 2027 estimates hold this price level constant. Seasonal ratios come from
five independent owners (one undated); ranges combine building-held-out residual quantiles
with provider-factor spread, without claiming calibrated seasonal coverage. Full fees and availability
are unverified. Main six-column tables on each flat page supply the owner prices; mobile tables
are ignored. The checked Wohnung I second main table repeats the 2026 heading;
its exact six date ranges match the other flats’ 2027 tables. That year inference
is disclosed while the published prices are displayed. Off-season is included,
but the broad portal snapshot contains no date-specific off-season quotes.

The September 2026 site-deployment failures were caused by a snapshot test
requiring Berlin and a fixed number of live elections after completed contests
were correctly retired. The test now checks eligibility at the snapshot date,
with a regression check for the September 20/21 retirement boundary.

Historical tariff research now retains 98 apartment/season/year records from
four owners (2025–2027), including the original owner season codes. Run
`python scripts/collect_amrum.py --history-html-dir /tmp/amrum-verified` to
re-extract the four downloaded source pages. A matched apartment/season year
effect is tested with equal owner weights and leave-owner-out validation. The
2027 year dummy currently worsens held-owner log RMSE (0.1307 vs 0.1081), so no
annual uplift is applied. 2025 has only one independent owner. This research
measures published room-rate changes, not realized bookings or historical fees.

`collect_amrum_archive.py` reads Internet Archive CDX indexes for 2025 and 2026
and extracts saved amrum.de property pages into `data/amrum_archive.json`. Use
`--fetch` for a network collection; cached replay is the default. Capture time
is retained separately from unknown tariff year and unknown stay season.

The lower-page historical chart shows sparse monthly archived asking prices and
a same-apartment index relative to the current September 2026 snapshot. It uses
current eligible apartment IDs, checks unchanged size/capacity for index pairs,
deduplicates unit-month captures and gives buildings equal total weight. Raw
prices exclude separate fees. Capture month is not stay month. Historical prices
and tested year effects are descriptive only and never enter the current model.

## AI Workbench downloads

The Work page links to `ai-workbench.html`. Its scripts and guides are static copies from the sibling `ai-workbench` repository so the downloads work independently of GitHub repository visibility. Refresh a reviewed release from this site’s root in Bash.

```bash
cp ../ai-workbench/{install-ai-workbench.sh,test-ai-workbench.sh,uninstall-ai-workbench.sh,QUICKSTART.md,README.md} downloads/ai-workbench/
(cd downloads/ai-workbench && sha256sum *.sh > SHA256SUMS.txt)
python3 scripts/package_workbench.py
python3 -m unittest discover -s tests -p test_workbench.py
```

Rebuild the ZIP after editing either Workbench page, its assets or downloads. Review the script diff and the guide together before publishing. The checksum list detects download errors. It does not authenticate the publisher.

## Google Analytics

All nine HTML pages load `assets/analytics.js`. The Google tag loads only
after opt-in. The footer reopens the choice. See the analytics section of
`impressum.html` for the visitor notice.

In GA4 Traffic acquisition, filter session source / medium to `cv / pdf`.
The session campaign is `cv_en` or `cv_de`. Session manual ad content
distinguishes `website`, `contact` and `portfolio`. Preserve these six URLs when
replacing the public PDFs. For other external links, `?ref=newsletter`
sets a referral source if there is no utm_source. Use generic labels only.

The `cv_click` event records `cv_language` and `cv_action` (open or download).
The `contact_click` event records `method` (email, contact_page or a profile
domain). Register these parameters as event-scoped custom dimensions in
GA4 for reporting. Clicks do not confirm a completed download or sent email.
