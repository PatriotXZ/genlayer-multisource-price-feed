# v0.4.0
# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }

import genlayer as gl
from genlayer.types import *

import json
import typing


# Asset registry: symbol -> (coingecko_id, coincap_id).
# Two independent public price APIs are queried for every update.
COINGECKO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
}
COINCAP_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
}

# Maximum tolerated relative deviation between the two sources: 1% (100 bps).
MAX_DEVIATION_BPS = 100


class MultiSourcePriceFeed(gl.contract.Contract):
    """
    A deterministic multi-source price feed.

    Every update is executed by all validators. Each validator independently
    fetches the SAME asset price from TWO unrelated public APIs (CoinGecko and
    CoinCap) and accepts the update only if both sources agree within
    MAX_DEVIATION_BPS. The accepted price is the average of the two sources,
    bucketed to three significant figures, which makes honest validators
    converge on the same value so gl.eq_principle.strict_eq can enforce
    identical results.

    This turns fragile real-world data into a single on-chain value that the
    whole network has re-verified: no single API can move the price, and any
    validator fetching manipulated or stale data breaks consensus instead of
    poisoning state.
    """

    # asset symbol -> price in USD as a string rounded to 3 significant figures
    prices: gl.storage.TreeMap[str, str]
    # asset symbol -> number of accepted updates
    update_counts: gl.storage.TreeMap[str, u256]

    def __init__(self):
        pass

    def _fetch_validated_price(self, asset: str) -> typing.Any:
        coingecko_id = COINGECKO_IDS[asset]
        coincap_id = COINCAP_IDS[asset]

        def fetch_and_validate() -> typing.Any:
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
3. If the deviation is greater than {MAX_DEVIATION_BPS} basis points, respond with {{"ok": false, "price_usd": "0"}}.
4. Otherwise compute the average of p1 and p2, round it to three significant figures
   (for example 97234.8 -> 97200, 203.44 -> 203, 0.52456 -> 0.525) and respond with
   {{"ok": true, "price_usd": "<rounded average as a string>"}}.

Respond in JSON:
{{
    "ok": bool,     // true only if both sources agree within {MAX_DEVIATION_BPS} bps
    "price_usd": str // averaged price rounded to three significant figures as a string, "0" if not ok
}}
It is mandatory that you respond only using the JSON format above,
nothing else. Don't include any other words or characters,
your output must be only JSON without any formatting prefix or suffix.
This result should be perfectly parsable by a JSON parser without errors.
"""
            result = gl.nondet.exec_prompt(task).replace("```json", "").replace("```", "")
            return json.loads(result)

        # All validators run the identical fetch+validate routine and the
        # results must match, otherwise consensus fails.
        return gl.eq_principle.strict_eq(fetch_and_validate)

    @gl.public.write
    def update_price(self, asset: str) -> None:
        asset = asset.upper()
        if asset not in COINGECKO_IDS:
            raise gl.vm.UserError("Unsupported asset")

        validated = self._fetch_validated_price(asset)
        if not validated["ok"]:
            raise gl.vm.UserError("Price sources disagree beyond tolerance")

        try:
            update_id = self.update_counts[asset] + 1
        except KeyError:
            update_id = 1

        self.update_counts[asset] = update_id
        self.prices[asset] = str(validated["price_usd"])

    @gl.public.view
    def get_price(self, asset: str) -> dict[str, typing.Any]:
        asset = asset.upper()
        try:
            price = self.prices[asset]
            update_id = self.update_counts[asset]
        except KeyError:
            raise gl.vm.UserError("No price recorded for asset")
        return {
            "asset": asset,
            "price_usd": price,
            "update_id": update_id,
        }

    @gl.public.view
    def get_all_prices(self) -> dict[str, typing.Any]:
        result = {}
        for asset, price in self.prices.items():
            result[asset] = {
                "price_usd": price,
                "update_id": self.update_counts[asset],
            }
        return result

    @gl.public.view
    def get_supported_assets(self) -> list[str]:
        return list(COINGECKO_IDS.keys())
