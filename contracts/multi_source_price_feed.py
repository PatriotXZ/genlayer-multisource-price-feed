# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

import json
from dataclasses import dataclass
from genlayer import *


# Asset registry: symbol -> (coingecko_id, coincap_id).
# Two independent public price APIs are queried for every update.
ASSETS = {
    "BTC": ("bitcoin", "bitcoin"),
    "ETH": ("ethereum", "ethereum"),
    "SOL": ("solana", "solana"),
}

# Maximum tolerated relative deviation between the two sources: 1% (100 bps).
MAX_DEVIATION_BPS = 100


@allow_storage
@dataclass
class PriceRecord:
    asset: str
    price_usd: u256
    update_id: u256


class MultiSourcePriceFeed(gl.Contract):
    """
    A deterministic multi-source price feed.

    Every update is executed by all validators. Each validator independently
    fetches the SAME asset price from TWO unrelated public APIs and accepts
    the update only if both sources agree within MAX_DEVIATION_BPS. The
    accepted price is the average of the two sources, bucketed to three
    significant figures, which makes honest validators converge on the same
    value so gl.eq_principle.strict_eq can enforce identical results.

    This turns fragile real-world data into a single on-chain value that the
    whole network has re-verified: no single API can move the price, and any
    validator fetching manipulated or stale data breaks consensus instead of
    poisoning state.
    """

    prices: TreeMap[str, PriceRecord]
    update_counts: TreeMap[str, u256]

    def __init__(self):
        pass

    def _fetch_validated_price(self, asset: str) -> dict:
        coingecko_id, coincap_id = ASSETS[asset]

        def fetch_and_validate() -> str:
            cg_data = gl.nondet.web.render(
                f"https://api.coingecko.com/api/v3/simple/price?ids={coingecko_id}&vs_currencies=usd",
                mode="text",
            )
            cc_data = gl.nondet.web.render(
                f"https://api.coincap.io/v2/assets/{coincap_id}",
                mode="text",
            )

            task = f"""
You are validating a crypto asset price from two independent sources.

Asset symbol: {asset}

Source 1 (CoinGecko) payload:
{cg_data}

Source 2 (CoinCap) payload:
{cc_data}

Instructions:
1. Extract the current USD price of {asset} from each payload as a number.
2. Compute the relative deviation: abs(p1 - p2) / ((p1 + p2) / 2) * 10000, in basis points.
3. If the deviation is greater than {MAX_DEVIATION_BPS} basis points, respond with {{"ok": false, "price_usd": 0}}.
4. Otherwise compute the average of p1 and p2 and round it to three significant figures
   (for example 97234.8 -> 97200, 203.44 -> 203, 0.52456 -> 0.525).
5. Respond with {{"ok": true, "price_usd": <rounded average as a JSON number>}}.

Respond in JSON:
{{
    "ok": bool,   // true only if both sources agree within {MAX_DEVIATION_BPS} bps
    "price_usd": number // averaged price rounded to three significant figures, 0 if not ok
}}
It is mandatory that you respond only using the JSON format above,
nothing else. Don't include any other words or characters,
your output must be only JSON without any formatting prefix or suffix.
This result should be perfectly parsable by a JSON parser without errors.
"""
            result = gl.nondet.exec_prompt(task, response_format="json")
            return json.dumps(result, sort_keys=True)

        # All validators run the identical fetch+validate routine and the
        # results must match byte-for-byte, otherwise consensus fails.
        return json.loads(gl.eq_principle.strict_eq(fetch_and_validate))

    @gl.public.write
    def update_price(self, asset: str) -> None:
        asset = asset.upper()
        if asset not in ASSETS:
            raise Exception("Unsupported asset")

        validated = self._fetch_validated_price(asset)
        if not validated["ok"]:
            raise Exception("Price sources disagree beyond tolerance")

        update_id = self.update_counts.get(asset, 0) + 1
        self.update_counts[asset] = update_id
        self.prices[asset] = PriceRecord(
            asset=asset,
            price_usd=u256(int(validated["price_usd"])),
            update_id=u256(update_id),
        )

    @gl.public.view
    def get_price(self, asset: str) -> dict:
        asset = asset.upper()
        if asset not in self.prices:
            raise Exception("No price recorded for asset")
        record = self.prices[asset]
        return {
            "asset": record.asset,
            "price_usd": int(record.price_usd),
            "update_id": int(record.update_id),
        }

    @gl.public.view
    def get_all_prices(self) -> dict:
        return {
            asset: {
                "price_usd": int(record.price_usd),
                "update_id": int(record.update_id),
            }
            for asset, record in self.prices.items()
        }

    @gl.public.view
    def get_supported_assets(self) -> list:
        return list(ASSETS.keys())
