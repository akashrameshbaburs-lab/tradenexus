#!/usr/bin/env python
"""Benchmark three analytics endpoints against a live uvicorn server.

Records per-request latencies, then reports p50/p95/p99 and closed-loop RPS.
Writes a JSON artifact next to the output path so README numbers are traceable.

Usage:
    .venv\\Scripts\\python.exe scripts\\bench_analytics.py --base-url http://127.0.0.1:8010 ^
        --requests-per-endpoint 200 --concurrency 12 --out bench_results.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

import httpx

ENDPOINTS = [
    "/api/v1/analytics/top-partners?reporter=IND&year=2024&flow=EXPORT&limit=10",
    "/api/v1/analytics/trade-balance?reporter=IND&year=2024",
    "/api/v1/analytics/commodity-mix?reporter=IND&year=2024&flow=EXPORT&limit=10",
]


def percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * (pct / 100.0)
    lower = int(rank)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = rank - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def summarize(latencies: list[float], elapsed_seconds: float) -> dict[str, object]:
    ordered = sorted(latencies)
    return {
        "requests": len(ordered),
        "rps": round(len(ordered) / elapsed_seconds, 2) if elapsed_seconds > 0 else 0.0,
        "p50_ms": round(percentile(ordered, 50), 2),
        "p95_ms": round(percentile(ordered, 95), 2),
        "p99_ms": round(percentile(ordered, 99), 2),
        "mean_ms": round(statistics.fmean(ordered), 2) if ordered else 0.0,
        "max_ms": round(ordered[-1], 2) if ordered else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark TradeNexus analytics")
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--requests-per-endpoint", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--out", type=Path, default=Path("bench_results.json"))
    args = parser.parse_args(argv)
    if args.requests_per_endpoint < 1 or args.concurrency < 1:
        print("error: request count and concurrency must be positive", file=sys.stderr)
        return 2

    base = args.base_url.rstrip("/")
    with httpx.Client(timeout=args.timeout, limits=httpx.Limits(max_connections=args.concurrency + 5)) as client:
        health = client.get(f"{base}/healthz/ready")
        if health.status_code != 200:
            print(f"error: server not ready: {health.status_code} {health.text}", file=sys.stderr)
            return 1
        for path in ENDPOINTS:
            for _ in range(args.warmup):
                response = client.get(f"{base}{path}")
                response.raise_for_status()

        jobs = [path for path in ENDPOINTS for _ in range(args.requests_per_endpoint)]
        latencies: dict[str, list[float]] = {path: [] for path in ENDPOINTS}
        failures = 0

        def hit(path: str) -> tuple[str, float, int]:
            started = time.perf_counter()
            response = client.get(f"{base}{path}")
            duration_ms = (time.perf_counter() - started) * 1000.0
            return path, duration_ms, response.status_code

        wall_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = [pool.submit(hit, path) for path in jobs]
            for future in as_completed(futures):
                path, duration_ms, status = future.result()
                if status != 200:
                    failures += 1
                    continue
                latencies[path].append(duration_ms)
        wall_elapsed = time.perf_counter() - wall_started

    all_latencies = [value for values in latencies.values() for value in values]
    overall = summarize(all_latencies, wall_elapsed)
    per_endpoint = {
        path: summarize(values, wall_elapsed * len(values) / max(1, len(all_latencies)))
        for path, values in latencies.items()
    }
    result = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "base_url": base,
        "concurrency": args.concurrency,
        "requests_per_endpoint": args.requests_per_endpoint,
        "failures": failures,
        "wall_seconds": round(wall_elapsed, 3),
        "endpoints": ENDPOINTS,
        "overall": overall,
        "per_endpoint": per_endpoint,
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nwrote {args.out}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
