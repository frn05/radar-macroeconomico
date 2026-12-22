"""Cliente da nova API SGS OData do Banco Central."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urljoin

from radar.clients.http import get_json

SGS_BASE_URL = "https://www3.bcb.gov.br/sgspub/rest/odata"
SGS_SERIES_URL = f"{SGS_BASE_URL}/Series"
SGS_VALUES_URL = f"{SGS_BASE_URL}/Valores"


class SGSClient:
    def __init__(
        self,
        *,
        timeout: int = 30,
        max_attempts: int = 5,
        page_size: int = 20000,
    ):
        if not 1 <= page_size <= 20000:
            raise ValueError("page_size deve estar entre 1 e 20000")

        self.timeout = timeout
        self.max_attempts = max_attempts
        self.page_size = page_size

    def _request(self, url: str, params: dict[str, str | int] | None = None):
        return get_json(
            url,
            params=params,
            timeout=self.timeout,
            max_attempts=self.max_attempts,
        )

    def fetch_series(self, code: int | str) -> dict[str, Any]:
        """Consulta os metadados de uma série no catálogo SGS."""
        payload = self._request(
            SGS_SERIES_URL,
            {
                "$format": "json",
                "$filter": f"Codigo eq {int(code)}",
                "$top": 1,
            },
        )

        if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            raise ValueError("SGS Series: resposta OData inválida")

        if not payload["value"]:
            raise ValueError(f"SGS: série {code} não encontrada no catálogo")

        return payload["value"][0]

    def fetch_raw(
        self,
        code: int | str,
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        """Busca observações brutas da série no endpoint OData Valores."""
        if start > end:
            raise ValueError("data inicial não pode ser posterior à data final")

        series_code = int(code)
        params: dict[str, str | int] = {
            "$format": "json",
            "$filter": (
                f"CodigoSerie eq {series_code} "
                f"and Data ge {start.isoformat()} "
                f"and Data le {end.isoformat()}"
            ),
            "$orderby": "Data asc",
            "$top": self.page_size,
        }

        rows: list[dict[str, Any]] = []
        url = SGS_VALUES_URL

        while True:
            payload = self._request(url, params)

            if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
                raise ValueError("SGS Valores: resposta OData inválida")

            page = payload["value"]
            rows.extend(page)

            next_link = payload.get("@odata.nextLink") or payload.get("odata.nextLink")

            if next_link:
                url = urljoin(SGS_VALUES_URL, next_link)
                params = None
                continue

            if len(page) < self.page_size or params is None:
                break

            params["$skip"] = int(params.get("$skip", 0)) + len(page)

        return rows

    def fetch(
        self,
        code: int | str,
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        """Normaliza o retorno para codigo_serie, data_ref e valor Decimal."""
        normalized: list[dict[str, Any]] = []
        seen: set[date] = set()

        for row in self.fetch_raw(code, start, end):
            try:
                day = date.fromisoformat(str(row["Data"])[:10])
                value = Decimal(str(row["Valor"]))
            except (KeyError, ValueError, InvalidOperation, TypeError) as exc:
                raise ValueError(
                    f"SGS {code}: observação inválida: {row!r}"
                ) from exc

            if day in seen:
                raise ValueError(f"SGS {code}: data duplicada {day}")

            seen.add(day)

            normalized.append(
                {
                    "codigo_serie": str(code),
                    "data_ref": day,
                    "valor": value,
                    "valor_origem": str(row["Valor"]),
                    "source_payload": row,
                }
            )

        return sorted(normalized, key=lambda item: item["data_ref"])
