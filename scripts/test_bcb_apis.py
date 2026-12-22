"""Teste manual de conectividade BCB. Não grava dados no Aurora DSQL."""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from radar.clients import FocusClient, SGSClient
from radar.clients.http import BCBHTTPError

SERIES = {
    "12": ("CDI diário", 30),
    "432": ("Meta Selic", 30),
    "1": ("Dólar venda", 30),
    "10813": ("Dólar compra", 30),
    "433": ("IPCA mensal", 180),
    "189": ("IGP-M mensal", 180),
    "7326": ("PIB real anual", 1900),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("all", "sgs", "focus"), default="all")
    args = parser.parse_args()
    today = date.today()
    failures = 0

    if args.source in ("all", "sgs"):
        client = SGSClient()
        for code, (name, days) in SERIES.items():
            try:
                rows = client.fetch(code, today - timedelta(days=days), today)
                latest = rows[-1] if rows else None
                print(f"OK    SGS {code} ({name}): {len(rows)} registros; último={latest}")
            except (BCBHTTPError, ValueError) as exc:
                failures += 1
                print(f"FALHA SGS {code} ({name}): {exc}")

    if args.source in ("all", "focus"):
        try:
            rows = FocusClient(page_size=500).fetch_annual(
                start_date=today - timedelta(days=90)
            )
            print(f"OK    Focus anual: {len(rows)} registros")
            if rows:
                print(f"      Campos recebidos: {', '.join(rows[0].keys())}")
                print(f"      Amostra: {rows[0]}")
        except (BCBHTTPError, ValueError) as exc:
            failures += 1
            print(f"FALHA Focus anual: {exc}")

    print(f"\nFalhas: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
