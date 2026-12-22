"""Cliente da API Olinda para expectativas anuais do Boletim Focus."""
from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import urljoin

from radar.clients.http import get_json

FOCUS_ANNUAL_URL = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
    "ExpectativasMercadoAnuais"
)


class FocusClient:
    def __init__(
        self,
        *,
        timeout: int = 30,
        max_attempts: int = 5,
        page_size: int = 1000,
    ):
        if not 1 <= page_size <= 20000:
            raise ValueError("page_size deve estar entre 1 e 20000")

        self.timeout = timeout
        self.max_attempts = max_attempts
        self.page_size = page_size

    def fetch_annual(
        self,
        *,
        start_date: date,
        indicators: tuple[str, ...] = (
            "IPCA",
            "IGP-M",
            "Selic",
            "Câmbio",
            "PIB Total",
        ),
        base_calculo: int = 0,
    ) -> list[dict[str, Any]]:
        if not indicators:
            raise ValueError("informe ao menos um indicador Focus")

        escaped = [
            f"Indicador eq '{name.replace(chr(39), chr(39) * 2)}'"
            for name in indicators
        ]

        filters = [
            f"Data ge '{start_date.isoformat()}'",
            f"baseCalculo eq {base_calculo}",
            "(" + " or ".join(escaped) + ")",
        ]

        params: dict[str, str | int] = {
            "$format": "json",
            "$top": self.page_size,
            "$orderby": "Data asc",
            "$filter": " and ".join(filters),
        }

        rows: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        url = FOCUS_ANNUAL_URL

        while True:
            payload = get_json(
                url,
                params=params,
                timeout=self.timeout,
                max_attempts=self.max_attempts,
            )

            if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
                raise ValueError(
                    "Focus: resposta não contém a coleção OData 'value'"
                )

            page = payload["value"]

            for row in page:
                key = (
                    row.get("Indicador"),
                    row.get("Data"),
                    row.get("DataReferencia"),
                    row.get("baseCalculo"),
                )

                if key not in seen:
                    seen.add(key)
                    rows.append(row)

            next_link = payload.get("@odata.nextLink") or payload.get("odata.nextLink")

            if next_link:
                url = urljoin(FOCUS_ANNUAL_URL, next_link)
                params = None
                continue

            if len(page) < self.page_size or params is None:
                break

            params["$skip"] = int(params.get("$skip", 0)) + len(page)

        return rows
