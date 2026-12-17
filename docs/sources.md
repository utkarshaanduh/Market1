# Data sources: verification report

**Source and terms verification date:** 2026-12-14 (original findings below were observed live on this date).
**Actions smoke test:** 2026-12-18, user-triggered run #2. ECB and Frankfurter fetchers succeeded; AMFI returned a readable workbook but the parser rejected its sheet/header layout. No other sources were called.
**Scope:** sub-task 2 of the plan. Nothing here is a fetcher. This is the evidence that sub-task 3 builds on.

## How the checks were done

- HTTPS only, 15 to 40 second timeouts, a few requests per host (roughly 3 to 8), one second apart.
- Identifying user agent: `CapitalFlowMonitor-verification/0.1`. No cookies, logins, sessions or form posts.
- For each host: `robots.txt`, the terms/disclaimer page, the data page, and one sample file where a direct file URL existed.
- No CAPTCHA, WAF block or "access denied" was bypassed. Where a source blocked the request, that is the finding.
- Original source/terms checks ran from a residential Windows machine. The later Actions smoke test confirmed cloud-runner access to ECB and Frankfurter, and a readable AMFI workbook; AMFI parsing failed and is being corrected. Restricted or manual-only sources were not called. This smoke test does not re-verify source terms.

## Definitions

| Term | Meaning |
|---|---|
| `AUTOMATED` | A permitted, scriptable route exists (direct file or open API) and no term found prohibits automated access. |
| `MANUAL_UPLOAD` | No permitted automated route. The user downloads the official file in a browser and drops it into the app. |
| `NONE` | No usable route found, automated or manual. The series stays "No data". |
| `verified: true` (registry) | The series can be obtained as described. Route, terms and fields/units were all confirmed by looking at the live source. |
| `verified: false` | Something is unconfirmed. The `notes` field says what. A confirmed negative finding (for example "terms prohibit automation") does not make a series verified, because the series is not obtainable. |
| Coverage High | Type-correct data, at the expected frequency, via an `AUTOMATED` route, confirmed. |
| Coverage Medium | Type-correct data exists but needs manual upload, or it is automated but price-only, partial or proxy-quality. |
| Coverage Low | Proxy only, no permitted route found, or no data. |

## Summary

| Source | Route | Automation permitted? | Series affected | Registry verified |
|---|---|---|---|---|
| NSE FII/DII | Web page (JavaScript) | **No.** ToU prohibits it | EQ_FII_NET_NSE, EQ_DII_NET_NSE | false |
| NSDL FPI Monitor | HTML report, "Export to Excel" postback | **No.** "Reproduction, redistribution and transmission ... strictly prohibited"; no file/API route | EQ_FPI_NET_NSDL, GSEC_FPI_FAR_NET_NSDL, FPI_DEBT_NET_NSDL | false |
| AMFI monthly report | Direct `.xls` download | **Yes**, personal and non-commercial use only | MF_NET_FLOW_TOTAL, MF_AUM_TOTAL, GOLD_ETF_NET_FLOW | **true** |
| AMFI SIP data | Not located | Unknown | MF_SIP_INFLOW | false |
| RBI WSS | `.xlsx` and PDF behind a human-verification CAPTCHA | **No.** Automated access is actively blocked | BANK_DEPOSITS_AGG, FOREX_RESERVES | false |
| CCIL | HTML table, no download link found | **No.** ToU prohibits automation and copying non-downloadable content | GSEC_10Y_YIELD (access NONE) | false |
| SEBI Bulletin | PDF, listing loaded dynamically | Terms page not located; PDF parsing is fragile | CORPBOND_OUTSTANDING_SEBI, REIT_INVIT_FUNDS_SEBI_M, AIF_COMMITMENTS_SEBI_Q | false |
| SEBI AIF category-wise | Not located | n/a | AIF_CAT_II_DEBT | false |
| MCX | HTTP 403 on every URL | **No.** Blocked | COMMODITY_MCX_INDEX | false |
| NHB RESIDEX | JavaScript app plus quarterly PDF press release | Manual only | RESIDEX_INDEX | false |
| CDSL | No data endpoint found | n/a | none (no registry series uses it) | n/a |
| ECB reference rates (USD/INR) | Direct CSV zip / XML | **Yes**, free use with citation | USDINR | **true** |
| Frankfurter API (gold, silver, BTC) | JSON, no key | No terms or limits published. See caveats | GOLD_SPOT_INR_OZ, SILVER_SPOT_INR_OZ, BTC_USD_PRICE | **true** (with caveats) |
| REIT/InvIT prices | None permitted found | **No** | REIT_PRICE_INDEX | false |

Headline: **nearly every official Indian flow source forbids or blocks automation.** Only AMFI (monthly), the ECB-derived USD/INR rate, and a third-party aggregator for metals and Bitcoin can be fetched automatically. The "daily automated" goal therefore holds for prices, and for monthly mutual-fund data. It does not hold for FII/DII, FPI, RBI or yield data, which need manual upload (or written permission from the source).

---

## Per-source detail

### 1. NSE: FII/FPI & DII trading activity

| Field | Finding |
|---|---|
| Page | https://www.nseindia.com/reports/fii-dii (HTTP 200, `text/html`, about 310 KB). Title: "FII/FPI & DII trading activity on NSE, BSE and MSEI Reports". The meta description says the data is combined across NSE, BSE and MSEI. |
| Data format | The data is not in the HTML. The page is JavaScript-driven. A direct request to `/api/fiidiiTradeReact` returned HTTP 301 with no body. I did not pursue sessions or cookies to get past that. |
| Access method | **MANUAL_UPLOAD** |
| robots.txt | `User-agent: *`, `Allow: /`, `Disallow: /market-data-test`. robots.txt permits the path. The Terms of Use do not. |
| Terms | https://www.nseindia.com/nse-terms-of-use: *"User is prohibited to conduct any systematic or automated data collection activities (including scraping, data mining, data extraction and data harvesting) on or in relation to our Website / Mobile Application."* Copyright page (https://www.nseindia.com/nse-copyright): content may be downloaded *"for personal, non-commercial or educational purpose"* with acknowledgement. |
| Frequency | Daily (trading days). |
| Fields and units | **Not confirmed.** The values are rendered by JavaScript, so I did not see the fields. Expected: buy, sell and net value in INR crore for FII/FPI and DII. This must be confirmed against a real downloaded file. |
| GitHub Actions | Not tested. Moot, because automation is prohibited. |
| Caveats | The figures are **combined NSE + BSE + MSEI**, so the registry label "(NSE)" was misleading and has been renamed. NSE and NSDL both describe foreign flows. They stay separate series and are never summed. |

### 2. NSDL: FPI Monitor

| Field | Finding |
|---|---|
| Pages | Daily: https://www.fpi.nsdl.co.in/web/Reports/Latest.aspx. Monthly: `.../Reports/Monthly.aspx`. Archive: `.../Reports/Archive.aspx` (date picker). Index: `.../Reports/ReportsListing.aspx`. |
| Data format | HTML table (ASP.NET WebForms). "Export to Excel" is not a file URL. It copies the on-screen table into a hidden field and calls `__doPostBack('btnExcel')`, a session-state (`__VIEWSTATE`) postback. There is no CSV or API. |
| Access method | **MANUAL_UPLOAD**: the user clicks "Export to Excel" in a browser. I did not call the postback. |
| robots.txt | None served. `/robots.txt` returned the site's HTML page. |
| Terms | The disclaimer on the FPI pages: *"All proprietary rights in the information received shall remain the property of NSDL. Reproduction, redistribution and transmission of any information contained on the website are strictly prohibited."* The "Terms and Condition" text on the page is boilerplate for an e-voting service and is not clearly about this data. I applied the stricter disclaimer. Contact on the page: fpiassist[at]nsdl[dot]com. Written permission would be needed to automate. |
| Frequency | Daily, T-day provisional. Page text: *"Stock exchanges compile the provisional FII/FPI trade data ... on T day. The data in respect of confirmed FII/FPI trades is compiled on the basis of reports submitted to depositories by Custodians ..."* So the latest day is **provisional** and later revised. This fits the `status` column. |
| Fields and units (observed 14-Dec-2026) | Rows: Equity, Debt-General Limit, Debt-VRR, Debt-FAR, Hybrid, Mutual Funds (by scheme type), AIFs, Total. For Equity and Debt, sub-rows are "Stock Exchange" and "Primary market & others" plus a Sub-total. Columns: Gross Purchases (Rs. Crore), Gross Sales (Rs. Crore), Net Investment (Rs. Crore), Net Investment US$ million, and the INR/USD conversion used. Negatives are written in brackets, e.g. `(380.08)`. Example: Equity sub-total net = 2,493.54 crore. A derivatives table follows (futures/options contracts, amounts, open interest). |
| GitHub Actions | Not tested. Moot, because of the terms. |
| Caveats | **NSDL's daily report does not split debt into government and corporate.** It splits by limit route (General Limit, VRR, FAR). The FAR route is, per RBI, for specified government securities. That definition comes from RBI circulars and was not re-verified here. There are other NSDL reports (Debt Utilisation Status, quarterly net investment, sector-wise fortnightly) which I did not open. The equity figure includes "Primary market & others", so it is wider than the exchange-only NSE figure. Monthly.aspx shows a row dated 01-Dec-2026 with aggregated figures, and I did not confirm what period it aggregates. |

### 3. AMFI: monthly report (the one fully verified automated official source)

| Field | Finding |
|---|---|
| Listing page | https://www.amfiindia.com/research-information/amfi-monthly (HTTP 200). It lists every month's files. |
| File URL pattern | `https://portal.amfiindia.com/spages/am<mon><year>repo.xls` (also `.pdf`), where `<mon>` is a lowercase three-letter month. Example fetched: https://portal.amfiindia.com/spages/amnov2026repo.xls, HTTP 200, `application/vnd.ms-excel`, 111,616 bytes, a genuine OLE2 `.xls`. The listing showed files for Jan to Nov 2026, so the November report was out by 14 Dec. |
| Data format | `.xls` (legacy). Sheets: `MCR_MonthlyReport` (110 rows by 11 columns) and `NSR` (new schemes launched). |
| Access method | **AUTOMATED** (permitted direct download of a published file). |
| robots.txt | `www.amfiindia.com/robots.txt`: disallows only `/admin/`, `/login/`, `/search/`. `portal.amfiindia.com/robots.txt` returns 404, so no rules apply to the file host. |
| Terms | https://www.amfiindia.com/terms-of-use. Permitted use: *"... for your personal and non-commercial use only"*. Prohibited: *"You shall not store electronically any significant portion of any part of the Site."* I found no clause on robots or automated download. Storing a few figures a month is not "a significant portion". **If the app is ever shared or used commercially, ask AMFI for written permission.** |
| Frequency | Monthly. Published in the first days of the following month (the exact day was not measured). |
| Fields and units (observed Nov 2026) | Columns: Sr, Scheme Name, No. of Schemes, No. of Folios, Funds Mobilized, Repurchase/Redemption, **Net Inflow (+ve)/Outflow (-ve)**, **Net Assets Under Management (month-end)**, Average Net AUM, segregated-portfolio count, segregated-portfolio AUM. Money columns are labelled **INR in crore**. Rows are grouped by category (Debt, Equity, Hybrid, Life Cycle, Solution Oriented, Index, ETFs, Overseas FoF) with sub-totals. Values used by the registry: `Grand Total` net inflow -4,178.72 crore, net AUM 8,888,835.32 crore. `Gold ETF` (under VII Exchange Traded Funds) net inflow 9,076.77 crore, net AUM 169,192.53 crore. A `Silver ETF` row also exists. |
| GitHub Actions | 2026-12-18 run reached the source and returned a readable workbook, but AMFI parsing failed before storing rows. Header-selection fix awaits a new Actions run. |
| Caveats | Match rows by label, not by position, because the layout has changed over the years. "Grand Total" nets liquid and overnight fund swings that are not retail flows, so an equity-only sub-total ("Sub Total - II") may be more telling. The sheet has **no SIP data**. AUM includes market movement, so a rise in AUM is not an inflow. The legacy `.xls` format needs a reader. See the dependency note in the plan. |
| Sheet names and header detection | The worksheet name is **not stable**: `MCR_MonthlyReport` (Aug and Nov 2026), `MCR` (Jul 2026), `MCR Monthly Report` (Jun 2026). The fetcher selects the sheet by the complete `Scheme Name`, `Net Inflow` and `Net AUM` header, and detects the scheme-label column dynamically. Run #2 on 2026-12-18 did not match the live layout; the revised parser needs re-verification. Months before June 2026 were not checked. `.xls` reader decision: see `docs/dependencies.md`. |

### 3b. AMFI: SIP contributions (not found)

| Field | Finding |
|---|---|
| Finding | The monthly `.xls` has no SIP figures. I tried `/research-information/other-data/sip-trends` and `/mf-data/sip-data`; both returned 404. The monthly page and sitemap show no SIP link. |
| Access method | Unknown; recorded as `MANUAL_UPLOAD` with `verified: false`. The source file was not located, so this may only be available from AMFI's monthly press note or dashboard. |

### 4. RBI: Weekly Statistical Supplement (WSS)

| Field | Finding |
|---|---|
| Listing | https://www.rbi.org.in/Scripts/BS_viewWss.aspx (WSS Extract by year/month and sub-section). The sub-section list includes "Foreign Exchange Reserves" and "Scheduled Commercial Banks - Business in India". Latest weekly date seen: 11 Dec 2026. |
| File URLs | `.XLSX` and `.PDF` under `https://rbidocs.rbi.org.in/rdocs/Wss/DOCs/2T_<ddmmyyyy><hash>.XLSX` and `.../PDFs/...`. The hash is not predictable, so file URLs must be scraped from the listing. |
| Data format | XLSX and PDF. |
| Access method | **MANUAL_UPLOAD** |
| What happened | The listing pages answered HTTP 200 (HTML), so I read the file URLs from them. Requesting the XLSX returned an interstitial page: *"This question is for testing whether you are a human visitor and to prevent automated spam submission."* (a CAPTCHA). `https://www.rbi.org.in/robots.txt` returned **HTTP 418 "Unauthorised Access"**. `data.rbi.org.in/DBIE/` answered 200 but is a JavaScript app with no documented API. I did not try to get past the CAPTCHA. |
| Terms | https://www.rbi.org.in/scripts/Disclaimer.aspx, Copyright Policy: *"The material featured on this website may be reproduced accurately and without modification, subject to appropriate acknowledgement of the RBI as the source."* Manual use is therefore allowed. Automated access is blocked technically. |
| Frequency | Weekly. Bank business data follows RBI's fortnightly reporting cycle (not confirmed from a file). |
| Fields and units | **Not confirmed.** The files sat behind the CAPTCHA. Registry units (INR crore for deposits, USD million for reserves) are expectations. |
| GitHub Actions | Blocked from a home IP already, so assume blocked. |

### 5. CCIL: indicative yields

| Field | Finding |
|---|---|
| Page | https://www.ccilindia.com/tenorwise-indicative-yields (HTTP 200). Other pages: `/zcyc-parameters`, `/tenor-wise-term-money`. |
| Data format | HTML table only. No CSV, XLS or API link was found on the page. |
| Access method | **NONE**. No downloadable file was found, and clause 5.2 (below) forbids copying content that is not offered as a download. If CCIL provides a downloadable file (the User Guide, not read, may describe one), that file could be uploaded manually. |
| robots.txt | `User-Agent: *`, `Disallow:` (empty), so crawling is allowed by robots. The Terms of Use still forbid it. |
| Terms | https://www.ccilindia.com/documents/d/ccil/terms-of-use (PDF, read in full). Clause 4.8: *"The User shall not conduct any systematic or automated data collection activities which include but are not limited to scrapping, data mining, data extraction and data harvesting on or in relation to the Website."* Clause 5.2: *"Any Content that is not available in a downloadable form on the Website shall not be copied, web-scraped, modified, reproduced ..."* Page footer: *"CCIL does not authorize commercial use of the data available in its website without written permission."* |
| Frequency | Daily. Latest row seen: 2026-12-11. |
| Fields and units (observed) | `Date`, `Tenor Bucket`, `Security`, `YTM (%)`. Example rows: `9Y-10Y`, `6.94% GS 2036`, 7.2184. Buckets: 91D, 182D, 364D, 1Y-2Y, 4Y-5Y, 9Y-10Y, 13Y-15Y, 28Y-30Y, plus SGS/SDL. |
| Caveats | Clause 5.2 means that **even copying the HTML table by hand is not permitted**. A manual upload is only safe from a file CCIL provides. The "Data & Statistics User Guide" (https://www.ccilindia.com/documents/d/ccil/data-statistics-user-guide) was not read and may describe downloads. The "9Y-10Y" bucket is a benchmark-security yield, not an exact 10-year constant-maturity yield. |

### 6. SEBI

| Field | Finding |
|---|---|
| Pages | Reports & Statistics: https://www.sebi.gov.in/reports-and-statistics.html. The listing is loaded dynamically (the static HTML has no entries). Monthly Bulletin page example: https://www.sebi.gov.in/reports-and-statistics/publications/nov-2026/sebi-bulletin-november-2026_102951.html, which embeds a PDF: `https://www.sebi.gov.in/sebi_data/attachdocs/nov-2026/1796034497050.pdf` (HTTP 200, `application/pdf`, 31 pages). The filename is a random number, so it cannot be predicted. |
| Data format | PDF (narrative plus charts and tables). The "Annexure Tables" link was not opened. |
| Access method | **MANUAL_UPLOAD**. The URL is unpredictable, the listing is dynamic, and extracting numbers from a PDF is fragile. |
| robots.txt | `User-agent: *`, `Disallow:` (empty), `Disallow: /js`, `/hindi/js`, `/css`, `/hindi/css`. Crawling the pages is allowed. |
| Terms | **Not located.** I tried `/disclaimer.html`, `/terms-of-use.html`, `/terms-conditions.html` (404) and the home page footer (no link captured). Terms are therefore unread, so I make no claim either way. |
| Frequency | Monthly bulletin. AIF figures are quarterly inside it. |
| Fields and units (observed, Nov 2026 bulletin) | Outstanding corporate bonds: "₹61.9 lakh crore" as of October 2026 (source: CDSL and NSDL). Resource mobilisation table: "REITs/InvITs" **funds mobilised**, FY-to-date 14,435 and month 1,115 INR crore (October 2026). AIFs (page 17): commitments raised ₹18.7 lakh crore, funds raised ₹8.0 lakh crore, investments made ₹7.5 lakh crore at end Sep 2026. Lakh crore = 100,000 crore, so convert. |
| Caveats | The bulletin gives **all-AIF totals, cumulative**, not the Category I/II/III split. I found no category-wise AIF file, so a PE/VC series and a Category II debt (private credit) series cannot be sourced as the registry originally assumed. The bulletin has no "FPI net investment in corporate bonds" figure that I could see, only outstanding stock and issuance. The REIT/InvIT figure is funds raised (a proxy), not unit prices. |

### 7. MCX

| Field | Finding |
|---|---|
| Result | **HTTP 403 "Access Denied"** (Akamai) on every URL tried: `/`, `/robots.txt`, `/market-data/spot-market-price`, `/market-data/index-values`, `/terms-of-use`, `/disclaimer`. |
| Access method | **NONE**. Even the terms and robots files could not be read, so nothing about permitted use could be established. I did not try to get around the block. |
| GitHub Actions | Blocked from a home IP already. |
| Caveats | The Commodities domain has no verified source. International commodity price series (for example the World Bank's monthly price data) were **not evaluated** and could be a later alternative, though they are not MCX or Indian prices. |

### 8. NHB RESIDEX

| Field | Finding |
|---|---|
| Site | https://residex.nhbonline.org.in/ (HTTP 200). The page is a JavaScript app ("Loading..."). Menus: Data & Graphs, Disclaimer, HPI@Assessment Prices, HPI@Market Prices for Under Construction Properties, Press Releases. |
| Data format | Quarterly PDF press releases, e.g. `https://residex.nhbonline.org.in/DataUploadFormats/PressRelease_English/Press%20Release%20April-June%202026.pdf` (HTTP 200, `application/pdf`, 1 page). Releases up to **July-September 2026** are listed. Index levels sit in the interactive app, whose API I did not inspect. |
| Access method | **MANUAL_UPLOAD** |
| robots.txt | `residex.nhbonline.org.in/robots.txt` returned 404 (no rules). `www.nhb.org.in/robots.txt` is a Cloudflare-managed file: `Allow: /`, `Content-Signal: search=yes, ai-train=no, use=reference`, with named AI crawlers disallowed. |
| Terms | The RESIDEX "Disclaimer" page was not read. For www.nhb.org.in the copyright policy (https://www.nhb.org.in/copyright-policy/) says: *"Material featured on this portal may be reproduced free of charge in any format or media without requiring specific permission. This is subject to the material being reproduced accurately ... the source must be prominently acknowledged."* RESIDEX is on a different domain, so I do not assume this applies there. |
| Frequency | Quarterly. |
| Fields and units (observed) | The Apr-Jun 2026 release states growth rates only: 50-city HPI at assessment prices **+7.0% year-on-year** and **+2.7% quarter-on-quarter**, with city-level figures. **It does not state the index level.** |
| Caveats | The registry series is `INDEX_POINTS`. Only growth rates are in the PDF. Storing a q/q % change as the series value would make the triangle mean "growth sped up", not "prices rose", so I kept the index level as the target and flagged it unconfirmed. One request to the Jul-Sep PDF returned HTTP 403 once and 200 on retry, so expect intermittent blocks. |

### 9. CDSL

| Field | Finding |
|---|---|
| Result | https://www.cdslindia.com/ (HTTP 200). I found **no statistics or data download page** from the home page links. |
| robots.txt | Cloudflare-managed: `Content-Signal: search=yes, ai-train=yes, use=reference`, `Allow: /`, with named AI agents disallowed (e.g. Perplexity-User, FireCrawl, Claude-User, ChatGPT-User). |
| Terms | Disclaimer URL guess returned 404; not read. |
| Decision | **Not used.** No registry series depends on CDSL. SEBI's bulletin credits "CDSL and NSDL" as the source for corporate bond outstanding. Demat account counts would be participation counts, not flows. |

---

## Price sources

### 10. USD/INR: ECB euro foreign exchange reference rates (chosen)

| Field | Finding |
|---|---|
| URLs | Daily XML: https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml (latest `2026-12-11`: USD 1.0820, INR 100.0040). History: https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip (HTTP 200, `application/zip`, 644,970 bytes, `eurofxref-hist.csv`, 43 columns incl. `Date`, `USD`, `INR`; missing values written `N/A`). Daily CSV zip: `.../eurofxref.zip`. |
| Access method | **AUTOMATED** (published files). |
| robots.txt | `User-agent: *` with only per-language content-file `Disallow` patterns. The data files are not covered. |
| Terms | https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html: *"... users of this website may make free use of the information obtained directly from it subject to the following conditions: When such information is distributed or reproduced, it must appear accurately and the ECB must be cited as the source."* Cite the ECB wherever the series is shown or exported. |
| Frequency | Once per ECB business day. No values on weekends or TARGET holidays. Those days stay missing and must not be carried forward. |
| Fields and units | Rates are quoted per 1 EUR. **USD/INR = EUR/INR ÷ EUR/USD** (a derived cross rate). Check: 100.0040 ÷ 1.0820 = 92.42, and the Frankfurter ECB-only call returned 92.43 for 2026-12-11. |
| Caveats | This is an ECB-derived cross rate, **not the RBI or FBIL reference rate**. FBIL (Financial Benchmarks India) is available as a Frankfurter provider but its data stopped at 2026-12-07 with four missed publications, and FBIL's own terms were not reviewed, so it was not chosen. ECB fetch succeeded from GitHub Actions on 2026-12-18 (6 rows, 0 inserted because history already contained them). |

### 11. Gold, silver and Bitcoin: Frankfurter API (chosen, with caveats)

| Field | Finding |
|---|---|
| URLs | Base `https://api.frankfurter.dev`. v2 endpoints observed: `/v2/rates?base=XAU&quotes=USD&from=…&to=…`, `/v2/rate/USD/INR`, `/v2/providers`, `/v2/providers/{key}/rate/{base}/{quote}`. Provider-pinned: `…/v2/rates?providers=cm&base=BTC&quotes=USD&from=…&to=…`. Currencies list includes `XAU`, `XAG` (troy ounce) and `BTC`. |
| Data format | JSON (CSV/NDJSON also offered per the docs). No API key. |
| Access method | **AUTOMATED** |
| robots.txt | `User-agent: *`, `Allow: /`. |
| Terms | **No terms or rate limit are published** on the pages I read (home, methodology, llms.txt, README). The software is MIT licensed (https://github.com/lineofflight/frankfurter). The data comes from 132 providers (central banks and similar), each with its own terms, and most list no `terms_url`. The absence of a stated limit is not permission. Use it gently (a handful of requests a day), cache results, and treat it as best-effort. Self-hosting is offered by the project if reliability matters. |
| Frequency | Daily. Each provider publishes once or a few times a day. |
| Gold and silver | The default endpoint returns a **blend across central-bank fixings** (method: https://frankfurter.dev/methodology). Providers disagree: on 2026-12-14 XAU/USD was 3,729.39 (blend), 3,717.67 (NBP), 3,685.77 (BNR). The spread is about 2.9%, so the series is low precision. XAU on 12-11 and 12-12 had an identical USD rate, so **weekend values can be carried forward**; discard Saturday/Sunday rows or pin a provider that publishes only business days. |
| Gold vs Indian price | The series is **international spot, not the Indian domestic price**. 346,056 INR/oz ÷ 31.1035 × 10 ≈ 111,260 INR per 10 g (2026-12-11), while IBJA's page showed 125,145 per 10 g for 999 gold in its 11/12/2026 row (AM/PM labelling was ambiguous). The ~12% gap probably reflects domestic duty and premium (cause not verified). Direction-of-change is meaningful, the level is not comparable. |
| Bitcoin | Use `providers=cm` (Coin Metrics reference rate), **BTC/USD only**: 47,010.36 (12-10), 46,899.61 (12-11), 47,567.58 (12-12), 47,662.06 (12-13). It includes weekends. Licence for the Coin Metrics data: **CC BY-NC 4.0** (https://raw.githubusercontent.com/coinmetrics/data/master/LICENSE), so attribute and keep to non-commercial use. The unpinned blend gave a different number (47,600 on 12-10), so always pin the provider. CM does not supply INR, so INR would have to be derived with the ECB USD/INR on common dates. |
| GitHub Actions | Frankfurter fetch succeeded from GitHub Actions on 2026-12-18 (20 rows, 0 inserted because history already contained them). |

### 12. Candidates tried and rejected

| Candidate | What I saw | Decision |
|---|---|---|
| IBJA (ibjarates.com), Indian bullion benchmark | Homepage shows daily gold/silver rates. It advertises a **subscription API** ("To Subscribe ... email"). No robots.txt (404). Terms not read. | Not scraped: the owner offers a separate channel. A subscription would make the domestic price available (cost unknown). |
| CoinGecko API | Unauthenticated call returned BTC/INR (4,324,725). API terms require *"Powered by Coingecko"* attribution and compliance with rate limits set on the pricing page; the free Demo plan says "Attribution required". | Fallback only. Not chosen as the primary because of the key, attribution and limit regime. |
| Coinbase public prices | `/v2/prices/BTC-INR/spot` worked without auth, but BTC/INR was 4,744,611 vs about 4.32 M elsewhere (about +10%), and `?date=2026-12-10` gave BTC/USD 50,433.81 vs Coin Metrics 47,010.36 (about +7%). | Rejected: values are inconsistent. |
| Coin Metrics GitHub CSV (`btc.csv`) | Last populated row is 2026-05-23 (the 05-24 row has an empty price). | Rejected: stale for more than six months. |
| Yahoo Finance chart API | Returned an "OFFLIMITS" page and HTTP 404. | Rejected: blocked. |
| Stooq CSV | Returned a JavaScript proof-of-work check (`noindex,nofollow`). | Rejected: automation actively gated. |
| BSE API | HTTP 403 on the API URL. `robots.txt` URL returned the HTML app, not a robots file. | Rejected: blocked. |
| NSE / niftyindices for REIT/InvIT prices | NSE terms prohibit automation. niftyindices.com answered 200, but I located no permitted REIT/InvIT download and did not find its terms. | Not used. |
| FRED (OECD 10y yield, monthly) | Connection reset twice. | Not verified. |

**REIT/InvIT unit prices therefore have no verified automated route.** The registry keeps the series as `MANUAL_UPLOAD` (user exports prices from a broker or exchange).

---

## Registry changes made in this sub-task

These came from what the live sources actually provide:

| Old | New | Reason |
|---|---|---|
| `EQ_FII_NET_NSE` "(NSE)" | name now says NSE + BSE + MSEI combined | NSE's page covers all three exchanges. |
| `GSEC_FPI_NET_NSDL` | `GSEC_FPI_FAR_NET_NSDL` (Debt-FAR route) | NSDL does not split government vs corporate debt. FAR is the only government-securities-specific route. It understates total FPI G-sec flows. |
| `CORPDEBT_FPI_NET_NSDL` | `FPI_DEBT_NET_NSDL` (General Limit + VRR, all issuers) | Same reason. It is mixed-issuer debt, so it cannot honestly be called corporate. |
| `CORPDEBT_SEBI_MONTHLY` "net investment" | `CORPBOND_OUTSTANDING_SEBI`, `LEVEL` | The bulletin gives outstanding stock, not net investment. |
| `GOLD_PRICE_INR` (per 10 g), `SILVER_PRICE_INR` (per kg) | `GOLD_SPOT_INR_OZ`, `SILVER_SPOT_INR_OZ` (per troy oz, international) | The source is international spot. Domestic price needs IBJA (paid). |
| `REIT_INVIT_SEBI_Q` quarterly | `REIT_INVIT_FUNDS_SEBI_M` monthly | The SEBI bulletin reports it monthly. |
| `AIF_CAT_I_II_COMMITMENTS` | `AIF_COMMITMENTS_SEBI_Q` (all categories, cumulative) | No category split is published in the bulletin. |
| `BTC_INR_PRICE` | `BTC_USD_PRICE` | The only consistent daily source (Coin Metrics via Frankfurter) quotes USD. |

## Gaps

- **No permitted automated route:** NSE FII/DII, NSDL FPI, RBI (deposits, reserves), CCIL yields, SEBI bulletin, NHB RESIDEX, REIT/InvIT prices, MCX. Each needs a manual upload, written permission, or a paid vendor.
- **No route found at all:** AMFI SIP, SEBI category-wise AIF (PE/VC and private credit), MCX commodity index.
- **Fields not confirmed from a real file:** NSE, NSDL export, RBI, SEBI annexures, RESIDEX index levels. Sub-task 3's manual-upload loader should be written against sample files supplied by the user.
- **GitHub Actions reachability:** confirmed for ECB and Frankfurter; AMFI returned a readable file but its prior parser failed. Restricted/manual routes were not called. Other sources remain untested.
- **Domestic gold/silver prices** need IBJA's subscription API or manual entry.
- **Third-party dependency:** gold, silver and Bitcoin all rely on one open API (Frankfurter) with no published terms or SLA.
- **Terms pages not read:** SEBI (not found), MCX (blocked), RESIDEX Disclaimer, FBIL, CCIL Data & Statistics User Guide.

## V2 Excel tracker

No `.xlsx` file was present in the workspace on 2026-12-14, so no domain or column mapping was done. When the tracker is added, map its domains and columns against `config/series.yaml` and record the result in this folder.
