"""Smoke test das APIs do BCB. Só usa a biblioteca padrão do Python."""
import json
import sys
from datetime import date, timedelta
from urllib.request import Request, urlopen

HOJE = date.today()
SERIES = {  # código: (nome, dias para trás)
    12: ("CDI", 30),
    432: ("Meta Selic", 30),
    1: ("Dólar venda", 30),
    10813: ("Dólar compra", 30),
    433: ("IPCA", 180),
    189: ("IGP-M", 180),
    7326: ("PIB variação real", 1900),
}
FOCUS = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
    "ExpectativasMercadoAnuais?$format=json&$top=3&$orderby=Data%20desc"
    "&$filter=Indicador%20eq%20'IPCA'%20and%20baseCalculo%20eq%200"
)
ODATA_DOCS = "https://www3.bcb.gov.br/sgspub/rest/odata-docs"


def baixar(url):
    req = Request(url, headers={"User-Agent": "radar-smoke-test"})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def sgs(codigo, dias):
    inicio = HOJE - timedelta(days=dias)
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
        f"&dataInicial={inicio:%d/%m/%Y}&dataFinal={HOJE:%d/%m/%Y}"
    )
    dados = json.loads(baixar(url))
    assert dados and {"data", "valor"} <= dados[-1].keys(), "resposta vazia ou inesperada"
    return f"{len(dados)} linhas, última: {dados[-1]}"


def focus():
    dados = json.loads(baixar(FOCUS))["value"]
    assert dados, "resposta vazia"
    return f"{len(dados)} linhas, campos: {', '.join(dados[0])}"


def odata_docs():
    return f"página respondeu ({len(baixar(ODATA_DOCS))} caracteres)"


testes = [(f"SGS {c} {n}", lambda c=c, d=d: sgs(c, d)) for c, (n, d) in SERIES.items()]
testes += [("Focus IPCA", focus), ("SGS OData (só documentação)", odata_docs)]

falhas = 0
for nome, teste in testes:
    try:
        print(f"OK    {nome}: {teste()}")
    except Exception as erro:
        falhas += 1
        print(f"FALHA {nome}: {type(erro).__name__}: {erro}")

print(f"\n{len(testes) - falhas}/{len(testes)} testes passaram")
sys.exit(1 if falhas else 0)
