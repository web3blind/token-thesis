# Token Thesis 1.0 — verification record

Implemented and verified on **3 December 2026** as a local, runnable MCP/CLI agent-tool product. Source release and real-run demonstration are prepared; public hosting, publication and final competition submission are separate authorized actions, not claimed here.

## Automated and independent review

- `bash scripts/run_tests.sh -q`: **126 passing tests**. The suite also passed against clean-installed packages on Python **3.11.15** and **3.14.7**, in addition to the development interpreter **3.14.9**.
- Locked-dependency clean wheel runtime verified with MCP **1.30.0** and markdown-it-py **4.3.0**. Packaged economic workflow reads correctly without the source checkout or API key.
- Tests include actual subprocess MCP initialization, tools/list, resource reading and tools/call against explicitly synthetic fixtures. Live API verification is separate; no fixture was presented as a provider response.
- Coverage: exact mint identity; ticker ambiguity; Decimal/condition precision; null versus zero; units/scopes; field bounds and malformed optional data; forward/repeated/regressed/missing timestamps; immutable snapshots and concurrent atomic index updates; persisted recheck lineage and prior reasoning; changes to holders/history/supply/metadata/pools/documents; offline state access; citable-evidence checks; SSRF/redirect protections; total source deadline; inert source/assessment text and export safety.
- Independent read-only Codex source reviews found concrete defects, which were fixed with behavioral regressions. The final acceptance review accepted closure of all seven remaining findings, with no concrete issue open in that review scope. This is not a guarantee of zero defects or an external penetration-test certification.

## Real CoinGecko and MCP checks

- Authorized hackathon Pro `/ping`: HTTP 200. No key was printed.
- BONK's exact Solana mint was verified against token and coin identities. Token, info, pool, top-holder, OHLCV and coin-by-contract endpoints returned HTTP 200.
- A real analysis included **20 sampled pools**, **30 daily candles**, holder concentration and project pages actually read.
- `scripts/live_smoke.py` exercised **all seven MCP tools** through the actual stdio server with real provider requests, saving an interpretation and reassessing it. Local receipts are under ignored `state/`, not fabricated public fixtures.
- Repeated cached observations correctly returned `independent_update_confirmed: false`. A numeric condition did not revalidate a textual economic thesis. Reopen/recheck after process restart preserves the comparison endpoints and previous reasoning reference.
- Long-tail example: `FnLox4hs8zB3YefUyBdwFtTmZm7cMaNSHr5utV4Yswrm` (Agent HQ). Onchain token/info/pools/holders/history returned HTTP 200, with **8 sampled pools** and **30 candles**; `/coins/solana/contract/...` returned HTTP 404. Usable onchain research was retained while global coin evidence stayed unavailable. This is not a recommendation or authenticity certification.
- Solana's system-program address returned HTTP 404 as a non-token lookup and saved no fake successful analysis.
- Primary-source demo read BONK's homepage and About page, stored an attributed economic interpretation and correctly returned prior reasoning for agent review. Complete vesting/control was not inferred from those pages.

## Installation and artifacts

- Built the wheel, installed it in isolated clean environments using `requirements.lock`, ran the suite through the project test runner, read the packaged workflow and performed authorized live `/ping` calls from outside the source checkout.
- Prepared an MIT-licensed local source release, original packaged skill, CLI/MCP setup, public-data HTML examples, four screenshots, accessible demo transcript and draft submission copy. No public repository or remote release was created.
- Actual-run video: **39.334 seconds**, H.264, **1280×720**, silent with English labels. The recording executes real CLI subprocesses and displays condensed real responses on a dedicated local display, not a simulated product interface. It captures no shared authenticated browser. Complete ffmpeg decode succeeded; important screenshot text is visible and scopes are explicitly distinguished.
- Video-capable multimodal analysis was unavailable on the active provider; media QA instead used full decode, ffprobe and direct vision inspection of captured frames. No claim of successful video-model review is made.
- Real-browser HTML checks: one H1, English language metadata, no scripts/images, keyboard-focusable source links, and no horizontal overflow on desktop or a narrow 390-pixel emulation. This is a targeted accessibility check, not a complete WCAG certification.

## Secret and permission boundaries

The API key is stored locally in `.env`, mode `0600`, and sent only in a header to the fixed CoinGecko origin. Source/archive/wheel checks compare against the actual key bytes without displaying the value. No provider-key-bearing redirects, raw error bodies, private registration material, operator plans, runtime state or credential files are released.

No live Hermes configuration or toolset was changed, no gateway restarted, no wallet connected, no trades, spending, support messages, public upload or final submission occurred. The configured host must load the packaged workflow and register the provided MCP command; the package does not modify the host automatically.

## Follow-up: PUMP reader and empty-state MCP acceptance

The initial PUMP trial exposed a real size-bound failure: Pump.fun's official HTML pages exceeded the original 500,000-byte reader cap. The fixed reader accepts up to **2,000,000 bytes**, still reads at most limit+1, refuses larger bodies and keeps the existing 20-second subprocess deadline, public-DNS/IP-pinned TLS, safe redirects, noncompressed bodies and 16,000-character extracted-text bound. `source_too_large` now survives the worker protocol, persisted document reason and standalone MCP tool error code. Arbitrary worker error text is not echoed.

- Before implementation, all four new initial regressions failed, including the reproduced 1.3 MB page rejection. After the fix, the complete suite passes **132 tests** on the development interpreter and a freshly reinstalled Python 3.11 package. An independent read-only delta review accepted the patch and separately ran all six size/error-propagation regressions successfully. New tests include exact-limit acceptance/limit+1 rejection, bounded read/connection cleanup, nonsecret worker error translation, persisted unavailable coverage and the MCP tool's structured size error.
- Actual live **stdio MCP**, not direct helper/CLI substitution, was started with a new empty isolated state directory. `list_analyses` returned no analyses, `resolve_token(PUMP)` exposed ambiguity, and the selected mint was verified against its newly fetched official coin page.
- `analyze_token` read the three selected official Pump.fun URLs inside the product, and `fetch_project_source` independently returned their text through MCP. Announcement and identity documents are available; `/pump-token` is explicitly partial because its 37,637-character extracted text is limited to 16,000. Its buyback/disclaimer evidence is available without an external reader. No claim is made to have read the omitted newsletter tail.
- A new Russian interpretation was written from that new evidence only, then saved using `save_thesis` and rechecked with `recheck_analysis`. Original allocation and exact future vesting stayed unestablished rather than being copied from the old analysis.
- The baseline, annotated revision and recheck are separate immutable snapshots. A further fresh MCP process read back all three, verified the immutable original and retained interpretation/comparison, and exported Russian-labelled Markdown/HTML. Recheck again read all three documents (two available, one explicitly partial), without an external reader. Original thesis still requires agent review. Exact research IDs are retained in the private acceptance receipt, not published.
- All seven MCP tools were exercised in this new workflow. Receipts, raw evidence and research history remain private; the public repository receives code/tests/documentation, not the research state.

## Honest coverage limits

The host model supplies economic reasoning; CoinGecko numbers alone do not prove allocation, unlocks, holder rights or governance control. Project claims remain attributed and untrusted. Source reads may be partial, blocked, JavaScript-only or PDF; social presence is not social authenticity. Pool discovery is sampled, holder data beta, and reserves are not executable trade depth.

The optional supply-breakdown path was initially tested with synthetic valid/error responses; BONK reported no coverage. The follow-up PUMP MCP acceptance returned HTTP 200 and actual supply/non-circulating-wallet evidence from this endpoint. Such balances still do not establish original allocation or exact future unlock dates. Rate-limit failures are tested with synthetic transport responses rather than exhausting the real quota.

The source is published at https://github.com/web3blind/token-thesis. Public video hosting and the final competition submission remain separate authorized actions. Prize eligibility, team and payout details are not established by possession of an API key.
