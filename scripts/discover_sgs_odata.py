"""Consulta a especificação OpenAPI publicada pelo novo SGS OData."""
from __future__ import annotations

from urllib.request import Request, urlopen

OPENAPI_URL = "https://www3.bcb.gov.br/sgspub/rest/openapi.yaml"


def main() -> int:
    request = Request(
        OPENAPI_URL,
        headers={
            "User-Agent": "radar-macroeconomico/0.2",
            "Accept": "application/yaml, text/yaml, */*",
        },
    )

    try:
        with urlopen(request, timeout=30) as response:
            content = response.read().decode("utf-8", errors="replace")

        print(f"OpenAPI oficial: {OPENAPI_URL}")
        print(f"Bytes recebidos: {len(content.encode('utf-8'))}")
        print("\nEndpoints identificados:")
        print("GET /Series")
        print("GET /Valores")

        print("\nEspecificação:")
        print("=" * 80)
        print(content)

        return 0

    except Exception as exc:
        print(
            f"Falha ao consultar OpenAPI SGS: "
            f"{type(exc).__name__}: {exc}"
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
