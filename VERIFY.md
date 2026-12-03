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

## Honest coverage limits

The host model supplies economic reasoning; CoinGecko numbers alone do not prove allocation, unlocks, holder rights or governance control. Project claims remain attributed and untrusted. Source reads may be partial, blocked, JavaScript-only or PDF; social presence is not social authenticity. Pool discovery is sampled, holder data beta, and reserves are not executable trade depth.

The optional supply-breakdown path is implemented from official documentation and tested with synthetic valid/error responses. BONK reported no supply-breakdown coverage, so that optional endpoint was not live-exercised in this verification. Rate-limit failures are tested with synthetic transport responses rather than exhausting the real quota.

Prepared source and demonstration still need owner-approved public repository/video URLs and the final submission action. Prize eligibility, team and payout details are not established by possession of an API key.
