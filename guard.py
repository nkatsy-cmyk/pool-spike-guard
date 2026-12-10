#!/usr/bin/env python3
"""Read-only cross-pool spike triage for Solana."""
import argparse
import json
import math
import os
import re
import statistics
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

SOL = "So11111111111111111111111111111111111111112"
BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}\Z")
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
GT = "https://api.geckoterminal.com/api/v2"
CG = "https://api.coingecko.com/api/v3/onchain"
CG_PRO = "https://pro-api.coingecko.com/api/v3/onchain"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class API:
    def __init__(self):
        pro, demo = os.getenv("CG_PRO_KEY"), os.getenv("CG_DEMO_KEY")
        self.base = CG_PRO if pro else CG if demo else GT
        self.headers = {"Accept":"application/json","User-Agent":"PoolSpikeGuard/0.1"}
        if pro:
            self.headers["x-cg-pro-api-key"] = pro
        elif demo:
            self.headers["x-cg-demo-api-key"] = demo
        self.opener = build_opener(NoRedirect)

    def get(self, route, **params):
        req = Request(self.base + "/networks/solana/" + route + "?" + urlencode(params),
                      headers=self.headers)
        for attempt in range(2):
            try:
                with self.opener.open(req, timeout=12) as res:
                    return json.load(res)
            except HTTPError as e:
                if attempt or e.code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"Data API HTTP {e.code}") from None
                retry = e.headers.get("Retry-After", "")
                if retry.isdigit() and int(retry) > 5:
                    raise RuntimeError(f"Data API rate limited; try again in {retry}s") from None
                time.sleep(max(1, int(retry)) if retry.isdigit() else 2)
            except URLError:
                raise RuntimeError("Data API unreachable") from None

def price(x):
    try:
        v = float(x)
        return v if math.isfinite(v) and v > 0 else None
    except (ValueError, TypeError):
        return None

def rel(row, key):
    return row["relationships"][key]["data"]["id"].removeprefix("solana_")

def dex_family(dex):
    for family in ("raydium", "meteora", "orca", "pumpswap", "lifinity", "phoenix", "whirlpools"):
        if dex.startswith(family):
            return "orca" if family == "whirlpools" else family
    return dex

def select(rows, mint, target=None, depth=100000, ref_counter=None):
    eligible = []
    for row in rows:
        try:
            a = row["attributes"]
            addr, usd = a["address"], price(a["reserve_in_usd"])
            base, quote, dex = (rel(row, k) for k in ("base_token", "quote_token", "dex"))
            if (usd and BASE58.fullmatch(addr) and (base == mint) != (quote == mint)
                    and (not ref_counter or (quote if base == mint else base) == ref_counter)):
                eligible.append({"address":addr,"name":a["name"],"dex":dex,"reserve_usd":usd,
                                 "side":"base" if base == mint else "quote",
                                 "counter_mint":quote if base == mint else base})
        except (KeyError, TypeError):
            continue
    eligible.sort(key=lambda p:(-p["reserve_usd"], p["address"]))
    if not eligible:
        raise ValueError("No matching pools with reported reserves")
    t = next((p for p in eligible if p["address"] == target), None) if target else eligible[-1]
    if t is None:
        raise ValueError("Target pool not found for this mint")
    refs, seen = [], {dex_family(t["dex"])}
    for p in eligible:
        family = dex_family(p["dex"])
        if (p["reserve_usd"] >= depth and family not in seen
                and (not ref_counter or p["counter_mint"] == ref_counter)):
            refs.append(p)
            seen.add(family)
            if len(refs) == 3:
                break
    return t, refs

def candle_map(rows):
    out = {}
    for row in rows:
        try:
            ts, _, _, _, raw, volume = row
            p, v = price(raw), price(volume)
            if isinstance(ts, int) and ts % 60 == 0 and p and v:
                out[ts] = p
        except (TypeError, ValueError):
            continue
    return out

def evaluate(target, refs, ts, lookback=3, threshold=2.0, quiet=0.6, gap=1.5, depth=100000):
    def calc(p):
        c = p["candles"]
        old, new = c.get(ts-60*lookback), c.get(ts)
        return round((new/old-1)*100, 4) if old and new else None
    t = calc(target)
    rows = [{"address":p["address"],"dex":p["dex"],"return_pct":calc(p)} for p in refs]
    valid = [r["return_pct"] for r in rows if r["return_pct"] is not None]
    m = round(statistics.median(valid), 4) if valid else None
    reason, status = "target or two independent references lack aligned, non-empty candles", "INSUFFICIENT_DATA"
    if t is not None and len(valid) >= 2:
        # A median near zero is not agreement if two references moved in opposite directions.
        if abs(t) < threshold:
            status, reason = "NO_SPIKE", "target return is below the spike threshold"
        elif sum(abs(v) <= quiet for v in valid) >= 2 and abs(t-m) >= gap and target["reserve_usd"] < depth:
            status, reason = "ISOLATED_SPIKE", "shallow target jumped while at least two other DEXs stayed quiet"
        elif sum(v*t > 0 and abs(v-t) <= gap for v in valid) >= 2:
            status, reason = "CORROBORATED", "at least two other DEXs moved in the same direction by a similar amount"
        else:
            status, reason = "DIVERGENCE", "price move not clearly corroborated; evidence does not meet the isolated-spike rule"
    return {"status":status,"reason":reason,"candle_start_utc_epoch":ts,"lookback_min":lookback,
            "target_pct":t,"reference_median_pct":m,"references":rows,
            "target":{k:v for k,v in target.items() if k != "candles"}}

def synthetic(case):
    ts = 1800000000
    def pool(addr, dex, usd, end):
        return {"address":addr,"dex":dex,"reserve_usd":usd,"candles":{ts-180:100, ts:end} if end else {ts-180:100}}
    target = pool("synthetic-target", "target-dex", 22000, 104.1)
    pairs = {"isolated":[100.2,99.9],"corroborated":[103.9,104.0],"missing":[100.2,None],
             "disagreement":[103.9,96.1]}
    refs = [pool("synthetic-ref-"+str(i), "dex-"+str(i), 700000, v) for i,v in enumerate(pairs[case])]
    return evaluate(target,refs,ts) | {"source":"SYNTHETIC_OFFLINE", "mode":"fixture", "case":case}

def live(args):
    api = API()
    listed_at = int(time.time())
    rows = api.get(f"tokens/{args.mint}/pools", page=1)["data"]
    if args.target and not any(r.get("attributes",{}).get("address") == args.target for r in rows):
        rows += [api.get(f"pools/{args.target}")["data"]]
    target, refs = select(rows,args.mint,args.target,args.depth,args.ref_counter)
    # Pin a common closed window before querying any candles.
    ts = listed_at // 60 * 60 - 120
    for p in [target, *refs]:
        try:
            data = api.get(f"pools/{p['address']}/ohlcv/minute", aggregate=1, before_timestamp=ts+59,
                           limit=12, currency="usd", token=p["side"], include_empty_intervals="false")
            p["candles"] = candle_map(data["data"]["attributes"]["ohlcv_list"])
        except (RuntimeError, KeyError) as e:
            p["candles"] = {}
            print(f"Data missing for pool {p['address']}: {e}",file=sys.stderr)
    return evaluate(target,refs,ts,depth=args.depth) | {"source":api.base, "mode":"live",
            "mint":args.mint,"pool_metadata_observed_utc_epoch":listed_at,
            "reference_pool_selection":[{k:v for k,v in p.items() if k!="candles"} for p in refs]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",choices=("isolated","corroborated","missing","disagreement"),default="isolated")
    parser.add_argument("--live",action="store_true",help="fetch public Solana pool data, no trading")
    parser.add_argument("--mint",default=SOL)
    parser.add_argument("--target",help="specific Solana pool (default: smallest by reserve among top 20)")
    parser.add_argument("--ref-counter",default=USDC,help="counter-token mint for all pools (default: canonical Solana USDC)")
    parser.add_argument("--depth",type=float,default=100000,help="reference minimum pool reserve in USD")
    args = parser.parse_args()
    if not BASE58.fullmatch(args.mint) or not BASE58.fullmatch(args.ref_counter) or (args.target and not BASE58.fullmatch(args.target)):
        parser.error("Expected a Solana mint or pool address (base58)")
    if not math.isfinite(args.depth) or args.depth <= 0:
        parser.error("--depth must be a positive finite number")
    try:
        print(json.dumps(live(args) if args.live else synthetic(args.case),indent=2))
    except (RuntimeError, ValueError, KeyError, TypeError) as e:
        print(f"No verified market reading: {e}",file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
