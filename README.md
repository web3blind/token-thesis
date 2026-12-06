# Token Thesis

Evidence-first Solana token research and reassessment for AI agents, powered by **CoinGecko**.

A ticker is not an identity. A large pool is not a promise that an order can be sold. A report saved yesterday is not a fresh approval today.

Token Thesis combines a runnable Python CLI, standard stdio MCP server and an original [agent skill](skills/token-thesis/SKILL.md). CoinGecko provides the market/onchain evidence. Your host agent reasons about token economics, reads the cited project documents and saves its own economic conclusion. No second LLM subscription is required by this package.

**Read-only. No wallet access, trades, hosted account system or automatic investment/safety rating.**

## Setup

POSIX/Linux or macOS; Python 3.11+. State locking currently uses `fcntl` (native Windows is not supported).

```bash
git clone https://github.com/web3blind/token-thesis.git
cd token-thesis
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

Set `COINGECKO_API_KEY` in the process environment or create a local `.env` using `.env.example`. Use an existing CoinGecko Pro/Analyst key through a secret manager or protected input. Do not paste credentials into chat, commands, README, screenshots or the public repository. Restrict `.env` to mode `0600`. `.env` and runtime state are excluded from Git.

```bash
.venv/bin/token-thesis --env-file .env ping
.venv/bin/token-thesis --env-file .env resolve BONK
```

Search returns exact name/symbol candidates from the first Solana pool-search page, not an exhaustive registry. For ambiguity, select the correct mint instead of taking the first result. Address syntax checks do not prove that the asset is authentic.

## Reproducible research path

BONK's Solana mint below was verified against CoinGecko's live token/coin responses; it is an example, not an endorsement.

```bash
.venv/bin/token-thesis --env-file .env --state-dir state analyze \
  DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
.venv/bin/token-thesis --state-dir state list
.venv/bin/token-thesis --state-dir state show ANALYSIS_ID --format markdown
.venv/bin/token-thesis --env-file .env --state-dir state recheck ANALYSIS_ID
```

Replace `ANALYSIS_ID` with the returned snapshot ID. `show` and `list` work without API access. `analyze` reads one linked project homepage by default. Use `--no-web` to skip page fetching; repeated `--source https://...` selects project pages instead of the homepage. At most three selected pages are attempted per operation; remaining pages are explicitly deferred, not silently discarded. Expand evidence with `append-sources` without reloading market facts (see below). Source HTTP errors, oversized/JS/PDF limitations and missing provider coverage remain explicit.

For user-defined conditions, add for example:

```bash
.venv/bin/token-thesis analyze MINT \
  --conditions '[{"metric":"token_reserve_usd","op":">=","value":"500000"}]'
```

This means **token-side reserves**, not total two-sided pool TVL or executable sell depth. Supported comparisons: `>`, `>=`, `<`, `<=`. Conditions are optional, user-defined and never trading permissions. A numeric match with an unknown upstream timestamp is not a fresh confirmation.

An agent can persist its economic interpretation using MCP `save_thesis` or the CLI:

```bash
.venv/bin/token-thesis save-thesis ANALYSIS_ID thesis.txt --ref token --ref info
```

References must identify actually available source IDs or saved-document URLs from that snapshot. Reference existence does not prove a claim's truth; the agent must still attribute its claims. This returns a new annotated snapshot ID without mutating the old one. Recheck that new ID to retrieve the previous reasoning alongside fresh evidence; prose is explicitly marked for agent review, not automatically reapproved.

## MCP connection

Start the server with absolute paths so the host's working directory cannot redirect state or secret lookup:

```bash
/absolute/path/token-thesis/.venv/bin/token-thesis-mcp \
  --env-file /absolute/path/token-thesis/.env \
  --state-dir /absolute/path/token-thesis/state
```

Generic MCP client configuration (replace paths):

```json
{
  "mcpServers": {
    "token-thesis": {
      "command": "/absolute/path/token-thesis/.venv/bin/token-thesis-mcp",
      "args": ["--env-file", "/absolute/path/token-thesis/.env", "--state-dir", "/absolute/path/token-thesis/state"]
    }
  }
}
```

For Hermes, register the same stdio command/args using the host's current MCP configuration instructions, and load `skills/token-thesis/SKILL.md` as the analysis workflow. This repository does not edit Hermes core, auto-register tools, restart a gateway or modify live configuration.

Tools:
- `resolve_token(query)` — mint candidates and search limitations.
- `analyze_token(mint, conditions?, project_urls?, fetch_sources?)` — evidence bundle and immutable snapshot.
- `save_thesis(analysis_id, thesis, evidence_refs)` — persist the host agent's attributed interpretation as a revision.
- `recheck_analysis(analysis_id, fetch_sources?)` — new snapshot, comparable deltas, source/document changes and previous reasoning.
- `list_analyses(limit?)` and `get_analysis(analysis_id, format?, language?, section?, start?, limit?)` — offline manifest, focused data or readable export.
- `fetch_project_source(url)` — unsaved 16k-character preview only; not a full-document archive.
- `append_sources(analysis_id, urls)` — new immutable evidence revision; **no CoinGecko request**.
- `read_document(analysis_id, url, start=0, limit=4000)` — offline character slice, max 8000, exact citation and section offsets.
- `search_document(analysis_id, url, query, start=0, limit=5, context=200)` — literal, case-sensitive full-text search; max 10 hits, query 200 chars, context 1000 per side.
- `discover_links(analysis_id, url, start=0, limit=20)` — saved discovery links, max 50 per call (first 100 distinct HTTPS anchors, each at most 2048 characters).
- `set_coverage(analysis_id, coverage, attributed_to)` — new host-attributed per-question assessment revision.
- `attribute_holders(analysis_id, attributions, attributed_to)` — evidence-bound host classification; only confirmed staking may be excluded from the observed subset.
- `begin_research_pass(analysis_id, purpose)` — explicit new scoped budget root, preserved lineage/reasoning and invalidated review; no network or market-time refresh.

Ordinary snapshot responses are **compact manifests**. They retain metrics, source availability/provenance, document refs, control findings, concentration aggregates, coverage notes and budgets, not repeated raw pool/candle/holder arrays or saved prose. `response_projection` declares the focused sections. Read the actual data needed for a claim through native MCP, for example:

```json
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"pools","limit":50}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"holders.data.holders","limit":20}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"supply_breakdown"}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"previous_assessment"}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"comparison.evidence"}}
```

Sections use bounded dot paths through dict keys/list indices, for example `history.candles` or `pools.0.reserve_usd`. Selected lists/objects default to 20 items (max 50), selected strings to 4,000 Unicode characters (max 8,000); follow `next_start` and inspect `total`. A section can contain nested data: narrow the path/page if its result still exceeds budget. `documents` always remains a manifest; corpus text uses `read_document`/`search_document`. Coverage citations and saved reasoning are retrievable without a key, not deleted. Default comparison links become count/digest manifests; retained pools show changed fields, while full old/new observations remain in their snapshot sections. Full stored JSON is unchanged in CLI `show ID --format json`. A response exceeding the practical **128,000-character dual-representation** MCP bound returns `response_budget_exceeded`, its saved ID and focused-read/export guidance rather than silently cutting facts.

**Recovery and first reading:** `get_analysis` also accepts `view="manifest"`. It lists bounded child keys/types/counts without loading their values; omit `section` to navigate from the root. A `response_budget_exceeded` error supplies `suggested_tool` and a machine-executable `suggested_request`: follow that exact request, then the child requests, instead of guessing another oversized branch. Manifests default to five entries; ordinary object/array value reads still max50 items, text max8000 characters. For example, `previous_assessment` is an object: do not pass a1000-character text limit to it; use its default arguments or select `previous_assessment.text`. Typed pagination errors identify the field, value kind, bounds and a safe recovery request. Coverage allows at most12 evidence references **per question**, not12 across the ledger. Generic storage/provider errors still do not echo raw exception text.

Readable Markdown/HTML starts with identity/time, economic research status/currentness, material unresolved questions and saved reasoning **before** the technical dossier. Initial collection explicitly has no current interpretation; a recheck labels old reasoning review-required rather than presenting it as new. Facts, detailed sources/citations and deltas remain below. `usable` for a market means its data/identity/quality flags passed checks, **not sufficient liquidity**: high spreads and zero reported depth may remain valid observations, not endorsements.

## Explorer references for additional checks

The tool can provide **links, not acquired explorer data**, for a token and up to ten sampled holder addresses when the same identity-verified CoinGecko coin response identifies a supported explorer. Solscan and Solana Explorer references help a reader check the purpose of an address. The tool does not open these links, fetch explorer pages/API responses, copy labels, require an additional key or add a new data vendor.

Each reference must be treated as **not checked**. It is not a citation proving that a page was read, that a label exists, or that an address is a staking pool or exchange. Existing CoinGecko labels, amounts and shares remain attributed to CoinGecko, with the original total-supply denominator. Missing names mean unknown, not a single whale. Custody/staking/exchange names encountered independently do not themselves prove independent beneficial owners or remove centralized control; the existing evidence requirements for confirmed attribution and staking exclusions still apply.

Solana identifiers are case-sensitive. An original CoinGecko explorer URL is assessed separately from a canonical URL derived from the verified mint or typed holder address. A mismatched original stays mismatched; it is never silently repaired and called valid. Only recognized mainnet provider routes receive clickable canonical references. Unsupported/unsafe/other-network candidates are not treated as verified links. Generating a link does not establish that its destination currently exists or is accessible.

The report explains the optional check: inspect address purpose, custody/withdrawal powers and the basis of any provider label. This is **additional verification**, not a promise of more accurate information or an instruction to scrape. A person or agent independently following a link must respect the site's access conditions; these references grant no permission to bypass authentication, CAPTCHA or automation restrictions. API/document acquisition, reference generation and an independently performed browser check are separate actions.

References persist for offline inspection and use existing native focused reads. Recheck can update reference/sample context, but does not check external labels or imply that a label disappeared. Old snapshots are never rewritten; historical experimental metadata, if present, must not be presented as a fresh explorer observation by this feature.

## Investor API evidence

The API enrichment adds two bounded provider reads to an analysis/recheck; document expansion does not repeat them:

- `holders_history`: `/onchain/networks/solana/tokens/{mint}/holders_chart?days=30`. Exact token metadata is checked. The observed first/last dates, counts, change and actual point count are shown. `gap_count` counts adjacent intervals longer than 24 hours, not missing calendar days. Beta address counts do not measure unique people or prove adoption; a requested 30 days does not guarantee a complete monthly series.
- `market_tickers`: `/coins/{verified_id}/tickers?order=volume_desc&page=1&depth=true`. First page only, up to 100 rows; five ranked usable markets in the compact summary. It preserves spread, stale/anomaly/trading-incentive/trust fields and both provider-reported **2% price-move depth** directions. Malformed/unknown-quality or stale/anomalous rows have explicit exclusion reasons and remain in the focused raw sample. A null trust score stays unknown. No executable cross-venue sum, full-market share or absence-of-wash-trading claim is made.
- Supply diagnostics reuse the already fetched `supply_breakdown`: identity, supply-specific update time, non-circulating/outstanding values, unknown/anomalous wallet flags and denominator differences. `anomaly=true` means an unreliable wallet update; CoinGecko documents fallback to its last known-good balance pending review. Price time does not certify fresh supply. Wallet labels/balances are not team ownership or vesting terms.

**Depth orientation matters.** `cost_to_move_down_usd` describes a 2% fall in the pair's **base** price. If the researched token is the quote asset, this is not its sell-depth estimate. Even a correctly oriented provider estimate is not a guaranteed quote, order fill or sale proceeds. Ticker labels can format contract-address text; the exact canonical mint remains the asset identity, never a repaired label.

`investor_evidence` is the compact summary. Full bounded observations are stored under `investor_details`, omitted and declared in ordinary MCP manifests. Read through the existing native tool:

```json
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"investor_details.market_tickers.rows","start":0,"limit":10}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"investor_details.holders_history.raw_points","limit":50}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"investor_details.supply_inputs"}}
{"name":"get_analysis","arguments":{"analysis_id":"RETURNED_ID","section":"comparison.evidence.investor.markets"}}
```

Follow `next_start`. Large nested rows can exceed the response budget even below the item maximum: choose a smaller page/subpath; the saved data remains intact. Actual PUMP acceptance recovered a typed oversize on a 50-row raw request using 10-row native pages without refetching or recreating the baseline. Recheck stores semantic investor deltas, while ordinary comparison manifests expose a changed/digest/focused-section pointer. Raw observations and the prior interpretation survive offline restart; added sources do not auto-approve the economic question ledger.

**Unlock capability, reviewed 4 December 2026:** no documented future unlock/vesting calendar API was found in the [official endpoint catalog](https://docs.coingecko.com/reference/endpoint-overview) and index. That is a scoped API gap, not evidence that a token has no unlocks. Supply breakdown is not a future calendar. Historical circulating/total supply charts are documented Enterprise-only; the tested Analyst key returned HTTP 401 on the historical circulating chart while the other APIs worked. These charts are not requested by default, no upgrade is purchased, and they would still describe history rather than future vesting. There is no paid third-party scraping dependency.

## Deeper evidence and coverage-driven stopping

A successful HTTP request does not establish token economics. Persist selected official documents, inspect relevant sections (including later content), follow targeted links, and explicitly assess these question IDs:

`necessity_demand`, `value_flow_rights`, `supply_valuation`, `allocation_vesting_unlocks`, `liquidity`, `control_governance`.

Every new analysis starts with `question_coverage` = `missing`. The separate legacy `coverage` field remains compatible and is not the host's semantic verdict. Use `set_coverage` with a subset or all six questions; untouched questions keep their prior state. Each entry must contain exactly `status`, `notes` (1–2000 characters), and `evidence_refs` (at most 12). Statuses: `supported`, `partial`, `missing`, `conflicting`, `not_applicable`. Supported/conflicting claims require evidence. Non-applicability requires an explicit explanation, not a missing fact relabelled as irrelevant. `attributed_to` names the responsible host agent (1–120 characters). These are **agent judgments**, not tool-certified truth.

References for coverage are usable CoinGecko source IDs (e.g. `token`) or the exact `citation` object returned by a document read/search. Bare document URLs are not enough for question coverage. Citation fields are `analysis_id`, `requested_url`, `url` (final redirect destination), `content_sha256`, `start`, `end`, `chunk_sha256`. Offsets use zero-based Unicode characters in normalized extracted text, `[start,end)`; hashes are SHA256 of UTF-8 text, not the original HTML. Citation origin snapshot, token identity, requested/final URLs, full text and chunk hashes/offsets are checked. Store the returned object verbatim. Existence of a valid citation **does not prove** a claim follows from it.

Example MCP sequence (replace IDs/URLs with actual returned values):

```json
{"name":"append_sources","arguments":{"analysis_id":"RETURNED_ID","urls":["https://example.org/tokenomics","https://example.org/governance"]}}
{"name":"search_document","arguments":{"analysis_id":"NEW_REVISION_ID","url":"https://example.org/tokenomics","query":"vesting","limit":5,"context":400}}
{"name":"read_document","arguments":{"analysis_id":"NEW_REVISION_ID","url":"https://example.org/tokenomics","start":16000,"limit":4000}}
```

Then pass an entry such as `{"allocation_vesting_unlocks":{"status":"partial","notes":"Schedule is described but beneficiary attribution is unverified.","evidence_refs":[EXACT_RETURNED_CITATION_OBJECT]}}` to `set_coverage`, with `attributed_to` set to the actual host agent. `save_thesis` also accepts these citation objects (and retains backward compatibility with usable provider IDs/document URLs).

CLI parity (each write prints a **new ID**, use it for the next command):

```bash
.venv/bin/token-thesis --state-dir state append-sources ANALYSIS_ID --source https://example.org/tokenomics
.venv/bin/token-thesis --state-dir state discover-links NEW_ID https://example.org/tokenomics
.venv/bin/token-thesis --state-dir state read-document NEW_ID https://example.org/tokenomics --start 16000 --limit 4000
.venv/bin/token-thesis --state-dir state search-document NEW_ID https://example.org/tokenomics vesting --context 400
.venv/bin/token-thesis --state-dir state set-coverage NEW_ID coverage.json --attributed-to host-agent
.venv/bin/token-thesis --state-dir state save-thesis COVERAGE_ID thesis.txt --refs-file citations.json
```

`coverage.json` is the question-entry object; `citations.json` is an array of exact citation objects/provider IDs. No key is required for these operations; expansion uses only the public-source reader, while read/search/coverage/history are offline. Links are untrusted candidates, not authenticated project endorsements; DNS/public-IP/TLS checks occur when fetching, not when listing links.

### Explicit work budgets

Each analyze/append/recheck operation attempts at most **3 source fetches**, each with a **20-second total subprocess deadline**: at most **60 seconds source-network work** per operation, independent of how many URLs were selected. CoinGecko work in analyze/recheck has its own existing client limits; append never invokes it. Each explicit research pass has **24 cumulative unique requested URLs** and **48 attempted fetches**. Failures/interrupted reservations count, explicit retries count, redirects are bounded inside a fetch (4 hops), and duplicate URLs within an operation are deduplicated. A previously acquired full document is reused only after artifact validation; legacy excerpts are fetched again when explicitly appended. An atomic durable root ledger is shared by ancestor/sibling revisions and concurrent processes: returning to an older ID cannot reset counters. This is a per-pass protection, not a global account quota or lifetime research ceiling.

For a genuinely separate later investigation, `begin_research_pass(analysis_id, purpose)` or CLI `begin-research-pass ID --purpose "Reassess the documented weekly changes"` saves a new immutable scoped root. Purpose must contain 20–1000 characters and at least three distinct words. Previous-pass lineage/reasoning remains, coverage/thesis require review, and market timestamps do not refresh until a real recheck. Do not renew automatically merely to evade limits. Old pass siblings remain exhausted.

`research_budget` reports counters/limits, operation attempts, `deferred_urls`, and `exhausted`. `documents` explicitly marks unattempted selected sources `deferred` with operation/cumulative reasons. Submit deferred URLs in another `append_sources` call if budget remains. URLs beyond the 24-source declared scope are invalid input; an analysis at either cumulative limit is exhausted. No silent automatic crawl/retry loop. Failed URLs remain unavailable until explicitly retried. Recheck attempts the original selected URLs within the same budgets; later URLs may become deferred and require targeted append follow-up. This is not a way to revalidate all 24 pages instantaneously.

`research_status` remains `incomplete` when any topic is missing/partial/conflicting, needs review, or evidence work is deferred/exhausted. Only explicit host assessments of all six topics as supported/justifiably not applicable can yield `adequately_supported_for_declared_scope`. That label is not a blanket claim of complete knowledge. Inspect notes and references, seek contradictory evidence, and stop with unresolved gaps if the budget is spent.

Every evidence expansion/recheck marks previously authored coverage for review, conservatively even for unchanged source text. Prior reasoning moves to `previous_assessment` / `assessment_review=requires_agent_review`; it never becomes a contemporaneous conclusion merely because a revision was saved. New coverage assessments likewise retire an existing saved thesis, which the host can revise and save explicitly. Market facts retain `market_observed_at` separately from evidence revision time.

### Immutable full-document artifacts

The reader's first **16,000 characters are a preview**, not an irreversible cut. Full normalized extracted text (within the 2,000,000-byte network cap) is saved at `state/documents/SHA256.json`. Artifacts are content-addressed, schema/hash/length/section validated on reads and reuse, published atomically without replacing an existing file, and protected against symlink/path traversal. Concurrent writers may share identical content; snapshots remain distinct and index updates remain locked. Source URL/retrieval provenance is bound in the immutable snapshot, not inferred from a hash filename. There is no public arbitrary-artifact-read API: read/search require a referenced source in an indexed snapshot.

`full_text_available` and `document_ref` distinguish full stored documents from old snapshots containing only excerpts. Old state is not migrated or rewritten. A legacy excerpt/hash cannot reconstruct discarded text: use a new additive evidence revision. A document hash addresses extracted text, not authenticity. A saved preview does not prove that the agent read all sections; read/search responses provide auditable chunks and exact references. At most the first 200 heading offsets are exposed; literal search and sequential slices still reach all text. Source previews are at most 16k characters per document, links 100 per document, selected documents 24; full-document bodies never enter MCP analysis responses. Use the smaller slice/search tools instead of repeatedly requesting full snapshot JSON. Markdown/HTML exports show coverage, gaps/conflicts, budgets, citation hashes/offsets and full-text/preview provenance; they do not inline the complete document archive.

## Data and economic method

CoinGecko Pro is the core factual dependency, not a decorative price widget:
- `/onchain/search/pools` — exact name/symbol resolution on Solana.
- `/onchain/networks/solana/tokens/{mint}` — prices, normalized supply, FDV, available market cap, token-side reserves and volume.
- `.../{mint}/info` — websites/socials/description, holder distribution and timestamps where covered.
- `.../{mint}/pools` — first-page pool sample with base/quote identities; local ranking by sampled pool reserve.
- `.../{mint}/top_holders` — beta address concentration data.
- `.../{mint}/ohlcv/day` — up to 30 daily candles and actual coverage window.
- `/coins/solana/contract/{mint}` — coin-level identity, cross-platform supply and valuation.
- `/coins/{id}/supply_breakdown` — only if the coin response explicitly says available.

Each metric carries its unit, scope, source ID, retrieval time and upstream update time if provided. Null is not zero. All computations use Decimal; raw JSON keeps decimal precision, text reports round numbers. Provider FDV is not silently replaced by price × total/max. Cross-platform coin supply is not presented as the Solana mint supply. Pool sample sums are not full-market totals.

The host agent analyzes necessity/demand, who funds rewards, emission versus actual product revenue, allocation and unlocks, liquidity versus dilution, holder attribution, revenue rights and governance/control. These conclusions require evidence beyond market numbers. The client deliberately leaves unsupported economic verdicts `not_established`; use the skill to synthesize and save a reasoned conclusion, never a fabricated score.

Supply breakdown and holder balances do **not** establish original team allocation or future unlocks. Unknown insiders are not independent owners. A governance token does not automatically grant cash-flow rights. Links and verification badges do not certify investment safety.

## Persistence and reassessment

### Solana controls and holder concentration

The separate read-only `solana_controls` source probes fixed public HTTPS mainnet RPCs, verifies genesis/program/mint identity and parses the complete raw SPL/Token-2022 mint/TLV account. It distinguishes absent, detected and unavailable/unassessed controls: mint/freeze authorities, Permanent Delegate, transfer fees/authorities, Transfer Hook including **disabled but retained update authority**, default-frozen and nontransferable state. Unknown extensions remain unassessed. RPC/provider failure retains usable CoinGecko data, never a false clean result. Provenance includes finalized slot, retrieval time, raw account hash and pinned official layout source. A newer slot confirms control observation progress only, **not price freshness**. Program upgrade powers, key custody and individual token-account delegates/frozen balances are not audited; no overall safe-token verdict follows.

Concentration uses exact raw units and a labelled full mint-supply denominator. Raw provider figures and an adjusted **observed subset** remain distinct; it is not the true top-N nonstaking distribution. For `attribute_holders`, each observed address needs `category`, boolean `confirmed`, explanatory `notes` and exact document `evidence_refs`. Confirmed classifications require the subject address in the cited current text; only confirmed **staking** is excluded. Unknown, exchange, LP, vesting, treasury and custodian addresses are not automatically removed or called the team. This is `agent_attribution_not_verified_truth`, not onchain proof of ownership. New market observations invalidate active exclusions; lost source support requires review. CLI: `attribute-holders ID attributions.json --attributed-to HOST`.

`state/state.json` is a versioned, atomic index. `state/snapshots/ID.json` stores immutable research and annotated revisions. A POSIX lock prevents lost concurrent index updates. Rechecks save a new ID and never overwrite the initial snapshot.

Legacy budget bootstrap reads one snapshot payload at a time, retaining only compact lineage/counter/URL metadata. It reuses validated index membership and does not rewrite old snapshots or index rows. Bounds remain 10,000 indexed rows and 1,000 ancestry transitions; retained metadata has a 16 MiB string-accounting admission estimate (not a whole-process RAM guarantee). Excess/cyclic/missing/corrupt history refuses with an explicit operator-review error before fetch/reservation instead of silently pruning history or resetting counters. A 3,600-revision, 222 MB ordinary legacy corpus was verified under a 160 MiB child limit with all snapshot/index bytes unchanged.

Metrics are compared only for matching units and scopes; changed pool sets or measurement bases are reported separately. Missing evidence is not a negative market delta. Repeated upstream timestamps are flagged; a repeat call within CoinGecko's cache window is not independent confirmation. A changed sampled leading pool is not proof of total-market migration. A critical token-identity request failure creates no fake successful snapshot.

## Safety and limitations

- API key goes only in the fixed CoinGecko origin's request header. Redirects are refused; exceptions do not echo provider bodies, keys or headers.
- Provider requests have size/time limits and bounded retries for rate limits/transient server failures. The package does not request another key or buy a plan.
- Project text fetches allow only public HTTPS on port 443, validate DNS, pin the vetted IP for TLS, revalidate redirects, and enforce byte/time limits. They never carry the CoinGecko key.
- Document text, metadata and social links remain untrusted. No page text can grant new tool permissions. This is not a general browser, PDF reader, social sentiment monitor or complete security audit.
- No complete automatic vesting/insider attribution, no full-history exhaustiveness, no price-impact simulation, no automatic financial recommendation. A host agent must evaluate the evidence and unknowns.
- The stdio server is local and single-user. Do not expose it directly as a multi-user network service.

## Judge walkthrough and captured execution

This is a no-UI **agent tool product**, not an API dashboard: the original economic-analysis workflow is shipped inside the wheel and exposed as `token-thesis://workflow` over MCP (`token-thesis skill` over CLI). The host agent uses it to write and preserve its own attributed conclusion, then revisits the SAME reasoning and user conditions against new evidence. No second paid LLM is embedded in the package.

1. Install with the setup below, or with locked dependencies: `.venv/bin/python -m pip install -r requirements.lock` followed by `.venv/bin/python -m pip install -e . --no-deps`.
2. Start the stdio MCP server and read `token-thesis://workflow`. Resolve BONK, show the mint, analyze it, write a sourced assessment and save it with `save_thesis`.
3. Run `recheck_analysis` on the annotated ID. Open its returned ID in a NEW process: the comparison, baseline, prior reasoning, measurement scopes and observation freshness are saved, not merely remembered in chat.
4. Check a long-tail mint without a CoinGecko coin listing: `FnLox4hs8zB3YefUyBdwFtTmZm7cMaNSHr5utV4Yswrm` was live-verified on 3 December 2026. Its onchain endpoints worked; `/coins` returned 404 and the absent global supply/valuation evidence stayed unavailable. This is a technical coverage example, not a token endorsement.

Four screenshots from a **recorded actual CLI execution** of the earlier seven-tool workflow (condensed-output observer, not a simulated product interface). The later full-document/risk/14-tool additions are verified separately in VERIFY.md; this older capture is not claimed to demonstrate them:

![Exact token identity from the real CoinGecko Solana search](docs/assets/01-identity.png)
![Real market evidence with different pool and token reserve coverage](docs/assets/02-evidence.png)
![Saved economic reasoning with evidence references and an immutable ID](docs/assets/03-thesis.png)
![Actual recheck retaining the original reasoning and refusing to assert fresh cached data](docs/assets/04-recheck.png)

[Demo description and accessible transcript](docs/DEMO.md). [Example research export](docs/assets/sample-research.html). [Example persisted reassessment export](docs/assets/sample-recheck.html). These exports are real snapshots, **not current quotes**. No market change was inserted for a dramatic demo. The video is prepared locally; public video hosting and the final competition submission remain separate from this source publication.

## How CoinGecko API is used

CoinGecko supplies identity, prices, supply, valuation, reserves, pools, holders, history, links and observation metadata. Economic claims are linked back to these sources or explicitly read project documents. Missing coverage remains missing; market numbers never stand in for vesting, insider attribution or holder rights.

## How Solana is used

Every analysis is scoped to an exact 32-byte Solana mint. The product fetches Solana token/pool data, validates base/quote relationships and separates mint-level amounts from cross-platform coin supply. No wallet signature, transaction or program deployment is necessary for this read-only research workflow.

## Readable exports and offline history

```bash
.venv/bin/token-thesis --state-dir state show ANALYSIS_ID --language en --format markdown
.venv/bin/token-thesis --state-dir state show ANALYSIS_ID --language ru --format markdown
.venv/bin/token-thesis --state-dir state show ANALYSIS_ID --format html > report.html
.venv/bin/token-thesis skill
```

Report labels support English/Russian; saved assessment text stays in its original language. HTML is self-contained, uses escaped source text and a restrictive content-security policy, and loads no remote images or scripts. `list`, `show`, `save-thesis` and MCP local-state tools do not require a key. Only provider operations load credentials.

Rechecks persist exact comparison endpoints separately from annotated revision IDs. Scalar deltas include their own freshness; changed holders, candles, metadata, per-pool values, documents and supply breakdown are also detected. An advanced price-update timestamp does not certify fresh supply data. HTTP 200 and usable/citable evidence are distinct. Conditions use quoted decimal strings (or exact integers); binary float thresholds are refused. Numeric inputs outside the supported practical range (decimal exponent outside ±100 or strings longer than 256 characters) remain unavailable rather than overflowing the report.

Project fetches accept at most **2,000,000 bytes (2 MB)** and have a 20-second **total** subprocess deadline, including DNS, redirects and slow streaming, in addition to public-IP pinning. Oversized pages remain unavailable with `source_too_large` (also exposed by the standalone MCP source tool); the reader never silently treats a partial byte download as a complete source. Full extracted text is persisted for analyze/append/recheck; its 16k preview is explicitly distinguished from the complete artifact. Legacy excerpt-only snapshots stay excerpt-only until a new additive fetch. Explicit project URLs stay selected; discovered homepages are rediscovered on recheck.

## Development provenance

New implementation built on 2–3 December 2026 for Long Tail AI Agents. The package uses the public MCP SDK and CoinGecko endpoints, not an organizer starter with a new skin. Generic economic reasoning instructions are original; no private training chapters, private source messages, credentials or operator registration material are shipped.

## Verification

```bash
bash scripts/run_tests.sh -q
```

Tests use synthetic data, temporary state and a real MCP stdio round trip; they are not made-up live API responses. The runner unsets the real API key. Live verification is separate and requires an authorized key. See [VERIFY.md](VERIFY.md) for what was actually exercised and its limits.

## Attribution

Market and onchain data powered by [CoinGecko](https://www.coingecko.com/en/api). Official API documentation: [CoinGecko Docs](https://docs.coingecko.com/).

This is not an official CoinGecko product. The package does not ship a key or promise continued sponsored access. The current hackathon key expires on 31 December 2026; continued operation requires a suitable valid plan. Final hackathon submission and public video hosting are separate from this source release.
