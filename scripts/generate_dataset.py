#!/usr/bin/env python
"""Deterministically generate the synthetic TradeNexus dataset.

The output is a SYNTHETIC SAMPLE modelled on the UN Comtrade record schema.
It is generated, not downloaded, and must never be presented as real Comtrade
observations.

Usage:
    .venv\\Scripts\\python.exe scripts\\generate_dataset.py
    .venv\\Scripts\\python.exe scripts\\generate_dataset.py --seed 7 --out data\\trade_flows.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = PROJECT_ROOT / "data" / "trade_flows.csv"
COUNTRIES_PATH = PROJECT_ROOT / "data" / "countries.csv"
COMMODITIES_PATH = PROJECT_ROOT / "data" / "commodities.csv"

REPORTER = "IND"
YEARS = range(2019, 2025)
MONTHS = range(1, 13)
FLOWS = ("EXPORT", "IMPORT")

# Relative trade intensity per partner (dimensionless weights).
PARTNER_WEIGHTS = {
    "CHN": 1.00,
    "USA": 0.95,
    "ARE": 0.70,
    "SAU": 0.55,
    "RUS": 0.45,
    "DEU": 0.50,
    "GBR": 0.40,
    "JPN": 0.38,
    "KOR": 0.42,
    "SGP": 0.35,
    "AUS": 0.30,
    "CAN": 0.28,
    "ITA": 0.27,
    "FRA": 0.25,
    "BRA": 0.22,
    "NLD": 0.20,
    "VNM": 0.18,
    "MYS": 0.17,
    "THA": 0.16,
    "ZAF": 0.14,
}

COMMODITY_WEIGHTS = {
    "270900": 1.00,  # crude petroleum
    "300490": 0.80,  # medicaments
    "851713": 0.75,  # smartphones
    "720839": 0.65,  # hot-rolled steel
    "847130": 0.60,  # laptops
    "870380": 0.50,  # electric vehicles
    "901890": 0.40,  # instruments
    "940360": 0.30,  # furniture
    "100630": 0.30,  # rice
    "290531": 0.25,  # ethylene glycol
    "090111": 0.25,  # coffee
    "610910": 0.22,  # t-shirts
    "150710": 0.20,  # soybean oil
    "390760": 0.20,  # PET
    "520100": 0.18,  # cotton
}

# India-specific export bias: >1 means India exports more of this line.
EXPORT_BIAS = {
    "100630": 1.80,
    "300490": 1.60,
    "610910": 1.40,
    "720839": 1.20,
    "090111": 1.15,
    "520100": 1.10,
    "901890": 1.05,
    "270900": 0.30,
    "851713": 0.35,
    "847130": 0.40,
    "870380": 0.35,
}

# USD per unit, used to derive quantity from value.
UNIT_PRICES = {
    "090111": 3.50,
    "100630": 0.55,
    "150710": 1.10,
    "270900": 0.62,
    "290531": 0.90,
    "300490": 25.00,
    "390760": 1.20,
    "520100": 2.00,
    "610910": 8.00,
    "720839": 0.80,
    "847130": 520.00,
    "851713": 240.00,
    "870380": 18000.00,
    "901890": 150.00,
    "940360": 60.00,
}

UNITS = {
    "610910": "UNITS",
    "847130": "UNITS",
    "851713": "UNITS",
    "870380": "UNITS",
    "901890": "UNITS",
    "940360": "UNITS",
}

# Calendar seasonality for Indian trade (festive quarter peak, monsoon dip).
SEASONAL = [0.92, 0.95, 1.03, 1.00, 1.05, 0.98, 1.02, 1.04, 1.07, 1.12, 1.00, 0.90]
YEAR_TREND = {2019: 1.00, 2020: 0.92, 2021: 1.08, 2022: 1.22, 2023: 1.15, 2024: 1.28}

BASE_USD = 2_400_000.0
COMMODITIES_PER_MONTH = 9


def read_reference() -> tuple[list[str], list[str]]:
    with COUNTRIES_PATH.open(newline="", encoding="utf-8") as handle:
        countries = [row["iso3"] for row in csv.DictReader(handle)]
    with COMMODITIES_PATH.open(newline="", encoding="utf-8") as handle:
        commodities = [row["hs_code"] for row in csv.DictReader(handle)]
    partners = [iso for iso in countries if iso != REPORTER]
    missing = [iso for iso in partners if iso not in PARTNER_WEIGHTS]
    if missing:
        raise SystemExit(f"Partner weights missing for: {missing}")
    missing = [hs for hs in commodities if hs not in COMMODITY_WEIGHTS]
    if missing:
        raise SystemExit(f"Commodity weights missing for: {missing}")
    return partners, commodities


def generate(seed: int) -> list[dict[str, str]]:
    partners, commodities = read_reference()
    rows: list[dict[str, str]] = []
    for year in YEARS:
        for month in MONTHS:
            for flow in FLOWS:
                for partner in partners:
                    rng = random.Random(f"{seed}:{year}:{month}:{flow}:{partner}")
                    selected = rng.sample(commodities, COMMODITIES_PER_MONTH)
                    for hs_code in sorted(selected):
                        noise = rng.lognormvariate(0.0, 0.18)
                        bias = EXPORT_BIAS.get(hs_code, 1.0) if flow == "EXPORT" else 1.0
                        if flow == "IMPORT":
                            bias = 1.0 / bias
                        value = (
                            BASE_USD
                            * PARTNER_WEIGHTS[partner]
                            * COMMODITY_WEIGHTS[hs_code]
                            * YEAR_TREND[year]
                            * SEASONAL[month - 1]
                            * bias
                            * noise
                        )
                        value = max(1_000.0, value)
                        price_noise = rng.uniform(0.85, 1.15)
                        quantity = value / (UNIT_PRICES[hs_code] * price_noise)
                        rows.append(
                            {
                                "year": str(year),
                                "month": str(month),
                                "reporter_iso": REPORTER,
                                "partner_iso": partner,
                                "flow": flow,
                                "hs_code": hs_code,
                                "value_usd": f"{value:.2f}",
                                "quantity": f"{quantity:.3f}",
                                "quantity_unit": UNITS.get(hs_code, "KG"),
                            }
                        )
    rows.sort(
        key=lambda row: (
            int(row["year"]),
            int(row["month"]),
            row["flow"],
            row["partner_iso"],
            row["hs_code"],
        )
    )
    return rows


def write_csv(rows: list[dict[str, str]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "year",
        "month",
        "reporter_iso",
        "partner_iso",
        "flow",
        "hs_code",
        "value_usd",
        "quantity",
        "quantity_unit",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42, help="deterministic RNG seed")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output CSV path")
    args = parser.parse_args()
    rows = generate(args.seed)
    write_csv(rows, args.out)
    partners = {row["partner_iso"] for row in rows}
    total = sum(float(row["value_usd"]) for row in rows)
    print(f"wrote {len(rows):,} rows to {args.out}")
    print(f"years=2019-2024 months=1-12 partners={len(partners)} flows=2 hs_codes=15")
    print(f"total_value_usd={total:,.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
