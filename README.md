# Multi-Source Price Feed — GenLayer Intelligent Contract

A deterministic price-oracle primitive for GenLayer. Every price update is
fetched from **two independent public APIs** and written on-chain only when
both sources agree within a fixed tolerance — re-verified by every validator
in the network through GenLayer's Optimistic Democracy consensus.

## Why this exists

Smart contracts that need real-world prices usually trust a single oracle
pushing data on-chain. On GenLayer, validators can fetch and re-verify web
data themselves, so the trust model can be stronger: **no single API can move
the price**, and a validator reading manipulated or stale data breaks
consensus instead of poisoning contract state.

This contract is a reusable building block for lending, settlement,
parametric payouts, and any Intelligent Contract that consumes external
prices.

## How consensus is used

`update_price(asset)` runs the identical routine on every validator:

1. **Two independent fetches** — `gl.nondet.web.render` pulls the USD price
   of the asset from CoinGecko and from CoinCap (unrelated APIs, unrelated
   infrastructure).
2. **Cross-source validation** — an LLM extraction step
   (`gl.nondet.exec_prompt`, JSON-formatted) parses both payloads, computes
   the relative deviation in basis points, and rejects the update if it
   exceeds `MAX_DEVIATION_BPS` (100 bps = 1%).
3. **Deterministic bucketing** — the accepted value is the average of the
   two sources rounded to three significant figures. Bucketing makes honest
   validators converge on the exact same number even when raw source values
   differ slightly, so consensus is achievable on real-world float data.
4. **Strict equivalence** — the whole routine is wrapped in
   `gl.eq_principle.strict_eq`: every validator's result must match
   byte-for-byte, otherwise the transaction fails consensus and no state is
   written.

The result is a single on-chain price that the entire validator set has
independently sourced and agreed on — not a value one party asserted.

## Contract API

| Method | Type | Description |
| --- | --- | --- |
| `update_price(asset)` | write | Fetches, cross-validates and stores the price for `BTC`, `ETH` or `SOL`. Raises if sources disagree beyond 1%. |
| `get_price(asset)` | view | Returns `{asset, price_usd, update_id}` for one asset. |
| `get_all_prices()` | view | Returns the latest validated record for every tracked asset. |
| `get_supported_assets()` | view | Lists the supported asset symbols. |

## Try it in GenLayer Studio

1. Open [GenLayer Studio](https://studio.genlayer.com/).
2. Create a new contract and paste `contracts/multi_source_price_feed.py`.
3. Deploy (no constructor arguments).
4. Call `update_price("BTC")` — the validators will fetch both APIs, and the
   transaction succeeds only if the prices agree within 1%.
5. Read the stored value with `get_price("BTC")`.

## Design notes and limitations

- **Tolerance vs. determinism.** Strict equality across validators requires
  a deterministic output, while live APIs return slightly different floats.
  The three-significant-figures bucket is the compromise: coarse enough for
  validators to converge, fine enough (~0.1% granularity) for downstream use.
- **Failure mode.** If the two sources genuinely diverge (an API outage, a
  bad print), `update_price` reverts — the contract prefers no update over a
  wrong update.
- **Extending.** Add an asset by extending the `ASSETS` registry with its
  CoinGecko and CoinCap IDs. Tolerance is a single module-level constant
  (`MAX_DEVIATION_BPS`).

## Files

- `contracts/multi_source_price_feed.py` — the Intelligent Contract
  (py-genlayer, tested against the GenLayer Studio environment).
