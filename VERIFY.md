# Verification record

Local implementation and verification performed on **3 December 2026**. This is a working local MCP/CLI prototype, not a claim of public deployment, full financial due diligence or final hackathon submission.

## Automated checks

- `bash scripts/run_tests.sh -q`: **77 passed**, including a real subprocess MCP initialization, tools/list and tools/call round trip against explicitly synthetic fixtures.
- Cases cover exact 32-byte mint validation, ambiguous ticker handling, unknown data versus zero, Decimal deltas, different scopes/units, invalid rules, immutable snapshots, concurrent state updates, traversal refusal, header-only authentication, sanitized errors, bounded retries, URL/DNS SSRF rejection and source text extraction.
- Saved assessments form immutable revisions, require references to available evidence, and are explicitly marked for host-agent review on recheck.
- Tested runtime: Python **3.14.9**, MCP SDK **1.30.0**, pytest **9.2.0**. Project declares Python >=3.11; older supported versions were not separately exercised here.

## Real provider and protocol checks

No fixture or invented response was substituted for these calls:
- CoinGecko Pro `/ping`: HTTP 200 using the authorized emailed hackathon Analyst key.
- CLI `resolve BONK`: returned BONK's verified Solana mint `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263`.
- Live token, token info, pools, top holders, token OHLCV and coin-by-contract endpoints: HTTP 200 for that mint.
- A research snapshot included **20 sampled pools**, **30 daily candles**, holder concentration, provider metadata, and the actual project homepage text.
- `scripts/live_smoke.py` ran the actual stdio MCP server and exercised **all seven tools**, including source fetching, assessment saving and rechecking. A local receipt is written to `state/live-mcp-receipt.json`; it is runtime data, not a public fixture.
- Immediate recheck correctly reported `independent_update_confirmed: false`; cached data was not claimed as a new independent observation.
- The Solana system-program address, valid base58 but not a token, returned HTTP 404. The failed identity lookup saved no fake successful analysis.
- Read `https://www.bonkcoin.com` and `/about`, wrote an attributed Russian economic assessment, saved it as a new immutable revision and rechecked it. The prior assessment was returned with `requires_agent_review`, not silently reapproved.

## Packaging and secret handling

- Built the wheel and installed it in a separate clean virtual environment outside the project. Its installed CLI successfully called live `/ping` using an explicitly selected secret file; its MCP entry point loaded successfully.
- Checked the actual key bytes against source/test/script/skill/state files and wheel members: no occurrence. The secret file remains local with mode `0600`; no key is included here.
- `.env`, runtime state, private plan/access receipts, virtual environments and build outputs are excluded from Git. No key was printed in chat, subprocess output or API URLs.
- No live Hermes configuration was modified, no plugin auto-registered, no gateway restarted, no wallet connected, no trades, no support messages, no public repository/publishing/submission.

## Scope limits

The host agent supplies economic reasoning using `skills/token-thesis/SKILL.md`; the MCP does not pretend that price/holders establish token utility, vesting or revenue rights. Only the explicitly read documents support the example. PDF/JS-only docs, all social posts, original allocation verification, complete unlock schedules and contract-level governance were not automatically examined. Holder data is beta and pool search is sampled.

The optional supply-breakdown path is implemented and documented from official CoinGecko docs; BONK reported `has_supply_breakdown: false`, so that path was not live-exercised in this run. Rate-limit failures are tested with synthetic transport responses, not by intentionally exhausting the real quota.

A final competition package still needs an approved public repository, demo artifacts and submission. A configured host must load the skill and register the provided MCP command; the live user's running toolset has not been changed mid-session.
