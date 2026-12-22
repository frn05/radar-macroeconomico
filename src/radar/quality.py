"""Regras de outlier e defasagem por série. Limiares iniciais: calibrar com o histórico."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Literal


@dataclass(frozen=True)
class SeriesRule:
    max_age_days: int
    max_change: Decimal
    # "percent": variação relativa (%). "absolute": diferença em unidades da série.
    mode: Literal["percent", "absolute"]


def _rule(age: int, change: str, mode: str) -> SeriesRule:
    return SeriesRule(age, Decimal(change), mode)


# Séries de taxa usam diferença absoluta: variação relativa perto de zero não tem sentido.
# A idade conta a partir da data de referência (mensais: dia 1; anual: 1º de janeiro).
RULES: dict[str, SeriesRule] = {
    "12": _rule(10, "0.02", "absolute"),
    "432": _rule(10, "3", "absolute"),
    "1": _rule(10, "10", "percent"),
    "10813": _rule(10, "10", "percent"),
    "433": _rule(80, "3", "absolute"),
    "189": _rule(80, "5", "absolute"),
    "7326": _rule(830, "15", "absolute"),
}


def find_outliers(points: list[tuple[date, Decimal]], rule: SeriesRule) -> list[date]:
    """Datas cuja variação contra a observação anterior excede o limite.

    Inclua no lote a última observação já carregada, para validar a primeira nova.
    """
    ordered = sorted(points)
    flagged = []
    for (_, previous), (day, current) in pairwise(ordered):
        change = abs(current - previous)
        if rule.mode == "percent":
            if previous == 0:
                flagged.append(day)
                continue
            change = change / abs(previous) * 100
        if change > rule.max_change:
            flagged.append(day)
    return flagged


def is_stale(latest: date | None, today: date, rule: SeriesRule) -> bool:
    return latest is None or (today - latest).days > rule.max_age_days
