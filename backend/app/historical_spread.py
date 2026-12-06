from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from app.historical_import import import_dukascopy_csv


def compare_bid_ask(bid_csv: bytes, ask_csv: bytes, *, timeframe: str, source_url: str) -> dict:
    bid, bid_manifest = import_dukascopy_csv(
        bid_csv, timeframe=timeframe, price_side="bid", source_url=source_url
    )
    ask, ask_manifest = import_dukascopy_csv(
        ask_csv, timeframe=timeframe, price_side="ask", source_url=source_url
    )
    bid_by_time = {c.timestamp: c for c in bid}
    ask_by_time = {c.timestamp: c for c in ask}
    common = sorted(bid_by_time.keys() & ask_by_time.keys())
    spreads = [
        ask_by_time[t].close - bid_by_time[t].close
        for t in common
    ]
    negative = sum(value < 0 for value in spreads)
    return {
        "dataset_class": "HISTORICAL_RESEARCH",
        "instrument": "XAUUSD",
        "timeframe": timeframe,
        "spread_measure": "ask_close_minus_bid_close_per_matching_candle",
        "spread_measure_limitation": "Candle-close proxy only; not tick-level executable spread.",
        "matched_candles": len(common),
        "bid_only_candles": len(bid_by_time.keys() - ask_by_time.keys()),
        "ask_only_candles": len(ask_by_time.keys() - bid_by_time.keys()),
        "negative_spread_count": negative,
        "spread_close_min": min(spreads) if spreads else None,
        "spread_close_median": statistics.median(spreads) if spreads else None,
        "spread_close_max": max(spreads) if spreads else None,
        "bid_quality_status": bid_manifest["quality_status"],
        "ask_quality_status": ask_manifest["quality_status"],
        "bid_sha256": bid_manifest["sha256"],
        "ask_sha256": ask_manifest["sha256"],
        "live_eligible": False,
        "backtest_eligible": False,
        "note": "No spread is inferred for unmatched timestamps; no interpolation or forward fill.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bid", required=True)
    parser.add_argument("--ask", required=True)
    parser.add_argument("--timeframe", choices=("m15", "h1"), required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = compare_bid_ask(
        Path(args.bid).read_bytes(), Path(args.ask).read_bytes(),
        timeframe=args.timeframe, source_url=args.source_url,
    )
    Path(args.output).write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
