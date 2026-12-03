# Demo — actual execution, not a concept video

The locally prepared MP4 is a 1280×720 H.264 recording, approximately 40 seconds, below the three-minute submission limit. It is intentionally silent; this page supplies an accessible transcript. The recording uses a dedicated local X display, never the owner's authenticated browser.

The observer runs the actual `token-thesis` CLI subprocesses against CoinGecko, then displays condensed responses. It is **not a simulated product interface or a fake terminal**. The full machine-readable results and immutable snapshots remain in private local state. No synthetic price/liquidity movement is inserted to dramatize the outcome. A repeat within the provider cache interval may legitimately show no independently confirmed update.

## Accessible transcript

1. **Identity.** Run `resolve BONK`. Show the returned name and exact Solana mint. Explain that ticker search is sampled and is not an authenticity certificate.
2. **Evidence.** Analyze that mint with two explicit project URLs and an example user-defined reserve threshold. Display actual price, provider market cap, token-side reserves across tracked pools, two-sided TVL of the first-page pool sample, holders and history coverage. These numbers have different scopes and do not measure executable sell depth. Allocation, unlocks and value capture are not inferred from them.
3. **Reasoning.** Save a cautious agent-authored economic interpretation with references to real available evidence. Return a new immutable annotated ID; the initial snapshot is unchanged. The interpretation does not claim that reference validation proves the prose's truth.
4. **Reassessment.** Recheck the annotated ID. Display exact new metric status counts, retained original reasoning, observation freshness and the need for economic review. Cached data is not declared to be an independent market confirmation. The baseline, comparison and prior-reasoning reference are persisted for reopening in another process.

All visible token data in the recording was returned during the recorded session. The research and reassessment HTML exports under `docs/assets/` are corresponding dated snapshots, not current prices.

## Reproduce the recording (optional development dependency)

The product itself needs no GUI. Recording additionally needs the standard `Xvfb` and `ffmpeg` executables and a Python build with Tk support.

```bash
.venv/bin/python scripts/record_demo.py
```

This executes provider calls using the locally configured key, writes four actual screenshots under `docs/assets/`, and saves `submission/token-thesis-demo.mp4`. It stops its owned GUI, recorder and X display when finished. Do not run this command to merely view an existing demo; it creates a fresh session and uses API quota.

## Publication state

The MP4 is prepared locally. No YouTube, Loom, X upload, public repository or competition submission was performed. A public video URL and approved repository URL must be added to the final submission after owner authorization. The exported source and sample research contain no API key or private registration materials.

Market and onchain data powered by [CoinGecko](https://www.coingecko.com/en/api).
