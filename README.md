# Radar Macroeconômico

Pipeline serverless de Engenharia de Dados para coletar indicadores macroeconômicos do Banco Central do Brasil (BCB), armazená-los em staging e publicá-los em um modelo analítico no Amazon Aurora DSQL.

## 1. Problema de negócio

Indicadores econômicos e expectativas de mercado são publicados por fontes e APIs distintas. O projeto automatiza a coleta recorrente, mantém rastreabilidade por execução e disponibiliza observações tipadas para análises posteriores.

## 2. Objetivos

- Ingerir séries históricas do SGS e expectativas anuais do Boletim Focus.
- Validar e normalizar os dados antes da publicação.
- Separar a persistência de staging da publicação analítica.
- Tornar execuções e publicações auditáveis por `run_id`.
- Demonstrar uma arquitetura de dados serverless testável e reproduzível.

## 3. Arquitetura da solução

O fluxo implantado usa o Amazon EventBridge Scheduler para iniciar uma máquina AWS Step Functions. Ela executa as Lambdas SGS e Focus em paralelo e, após ambas concluírem, invoca a Lambda de publicação. As funções de ingestão gravam no staging do Aurora DSQL; a publicação transforma e faz upsert dos dados no schema `analytics`.

O template SAM declara as Lambdas, a máquina de estados, as roles necessárias e um Scheduler inicialmente desabilitado. Veja [docs/architecture.md](docs/architecture.md) para o fluxo e seus contratos.

## 4. Diagrama

```mermaid
flowchart LR
    EB[EventBridge Scheduler] --> SF[AWS Step Functions]
    SF -->|paralelo| SGS[Lambda SGS]
    SF -->|paralelo| FOCUS[Lambda Focus]
    SGS --> STG[(Aurora DSQL<br/>schema staging)]
    FOCUS --> STG
    SGS -->|run_ids e métricas| SF
    FOCUS -->|run_ids e métricas| SF
    SF --> PUB[Lambda Publish]
    PUB -->|lê runs selecionados| STG
    PUB --> ANA[(Aurora DSQL<br/>schema analytics)]
    SGS -. logs .-> CW[Amazon CloudWatch]
    FOCUS -. logs .-> CW
    PUB -. logs .-> CW
    SF -. histórico .-> CW
```

## 5. Fontes de dados

| Fonte | Dados coletados | Interface |
|---|---|---|
| BCB SGS | CDI (12), Meta Selic (432), dólar venda (1), dólar compra (10813), IPCA (433), IGP-M (189) e PIB real (7326) | SGS OData |
| BCB Focus | IPCA, IGP-M, Selic, Câmbio e PIB Total; expectativas anuais com `baseCalculo=0` | API OData de Expectativas |

O arquivo [openapi-sgs.yaml](openapi-sgs.yaml) é a especificação local consultada para a API SGS OData e foi preservado como referência. Os períodos de consulta e os indicadores estão definidos no código; consulte [docs/architecture.md](docs/architecture.md).

## 6. Fluxo de ingestão

1. O Scheduler inicia a execução da Step Functions.
2. As Lambdas SGS e Focus consultam suas APIs, normalizam as respostas e validam os contratos.
3. Cada execução recebe um `run_id`; observações e metadados são persistidos no staging.
4. As Lambdas retornam à Step Functions identificadores de execução e contagens, não arrays de observações.
5. A Lambda Publish valida os resultados recebidos, carrega os runs esperados e publica os dados no schema analítico.
6. Falhas de ingestão impedem a publicação; os registros de staging são mantidos para análise.

## 7. Staging e publicação

O staging é persistente, separado por fonte e identificado por `run_id`. A carga grava lotes transacionais limitados; operações transitórias do Aurora DSQL são repetidas com backoff. A publicação seleciona os runs recebidos, elimina duplicatas pelas chaves naturais mantendo a observação mais recente e aplica upserts idempotentes em tabelas analíticas.

O staging não é removido automaticamente após a publicação. O módulo de limpeza existente não está conectado ao fluxo das Lambdas; não execute rotinas de limpeza em ambiente compartilhado sem validar o escopo.

## 8. Modelo analítico

O schema `analytics` contém dimensões de série e calendário, fatos macroeconômicos, expectativas Focus, indicadores anuais calculados e auditoria de execução. IPCA e IGP-M anuais são compostos geometricamente apenas quando há os 12 meses; o PIB anual preserva o valor publicado pelo SGS. O schema e as chaves estão descritos em [docs/data-model.md](docs/data-model.md).

## 9. Tecnologias

Python 3.12, AWS Lambda, AWS Step Functions, Amazon EventBridge Scheduler, Amazon Aurora DSQL, Amazon CloudWatch, SQL, Pydantic, psycopg, boto3, pytest e Ruff.

## 10. Estrutura do repositório

```text
.
├── README.md
├── docs/                 # arquitetura, modelo, implantação e operação
├── infra/                # template SAM e definição ASL
├── openapi-sgs.yaml      # especificação pública SGS OData
├── pyproject.toml
├── scripts/              # execução, diagnóstico e integração manual
├── sql/schema.sql        # DDL do staging e do modelo analítico
├── src/radar/            # clientes, contratos, ingestão e publicação
└── tests/                # testes unitários sem dependência do DSQL
```

## 11. Pré-requisitos

- Python 3.12.
- AWS SAM CLI para validar/construir ou implantar a aplicação.
- Para acessar o DSQL: uma conta AWS configurada na cadeia padrão de credenciais do boto3, permissões IAM compatíveis e acesso a um cluster Aurora DSQL existente.
- Acesso à internet para consultar as APIs públicas do BCB.

## 12. Configuração local

Crie um ambiente virtual e instale as dependências para desenvolvimento e AWS:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,aws]"
```

Para operações que acessam o banco, configure as variáveis no ambiente local. Não grave endpoints ou credenciais em arquivos versionados:

```powershell
$env:RADAR_DSQL_HOST = "<endpoint-do-cluster>"
$env:RADAR_AWS_REGION = "<regiao-aws>"
$env:RADAR_DSQL_DATABASE = "postgres"
$env:RADAR_DSQL_USER = "admin"
```

`RADAR_DSQL_HOST` é obrigatório. `RADAR_AWS_REGION` pode ser inferida do endpoint; porta (`5432`), database (`postgres`), usuário (`admin`) e timeout de conexão (`15` segundos) têm defaults no código. Credenciais AWS são obtidas pela cadeia padrão do boto3; não defina nem compartilhe chaves no repositório.

## 13. Execução local

Para testar somente as APIs públicas, sem conexão ou gravação no DSQL:

```powershell
python scripts\test_bcb_apis.py --source all
```

Para executar a ingestão completa localmente:

```powershell
python scripts\run_full_ingestion.py
```

**Atenção:** a execução completa escreve no staging e publica no schema analítico. Scripts em `scripts/` com nomes de smoke test, ingestão, recuperação ou publicação também podem criar, atualizar ou apagar dados. Revise [docs/operations.md](docs/operations.md) antes de executá-los e não os use em produção sem autorização.

## 14. Testes e qualidade

Os testes automatizados são locais e não exigem Aurora DSQL:

```powershell
python -m pytest -q
python -m ruff check .
python -m compileall -q src tests scripts
```

## 15. Implantação AWS

O cluster Aurora DSQL é uma dependência existente e não é criado pelo template. `DSQLHost` agora é parâmetro obrigatório, sem endpoint padrão no repositório; informe-o junto com o ARN do cluster pelo processo guiado de deploy, usando a configuração protegida do ambiente. O processo, permissões e cuidados com o Scheduler está em [docs/aws-deployment.md](docs/aws-deployment.md). A validação do template não implanta recursos.

## Evidências da implantação AWS

![Execução do pipeline no AWS Step Functions](evidencias/aws/01-step-functions.png)

*Execução do pipeline no AWS Step Functions, demonstrando ingestão paralela SGS/Focus e publicação no Analytics.*

![Três funções AWS Lambda implantadas](evidencias/aws/02-lambda.png)

*Três funções AWS Lambda implantadas, utilizando Python 3.12.*

![Grupos de logs do Amazon CloudWatch](evidencias/aws/03-cloudwatch.png)

*Grupos de logs do CloudWatch com retenção configurada em 14 dias.*

## 16. Monitoramento e auditoria

As Lambdas usam o role básico de execução para CloudWatch Logs. O staging mantém status, contagens, timestamps, hashes e erros por execução; `analytics.fato_execucao_pipeline` registra resultados de publicação. O template não configura alarmes ou retenção customizada de logs. Consultas e procedimentos de investigação estão em [docs/operations.md](docs/operations.md).

## 17. Agendamento diário

O agendamento implantado foi informado como habilitado para 07:00 no horário de Brasília. O template usa `cron(0 10 * * ? *)` em UTC (10:00 UTC = 07:00 em Brasília, UTC-3), mas cria o Scheduler com estado `DISABLED`; a habilitação deve ser confirmada explicitamente em qualquer implantação. O template não define um fuso horário próprio.

## 18. Segurança

O banco usa autenticação IAM para gerar tokens temporários de conexão; não há senha estática no código de conexão. O template concede `dsql:DbConnectAdmin` às três funções e usa o usuário DSQL `admin`. Essa configuração amplia o impacto potencial de uma função comprometida; antes de restringir, avalie roles de banco e permissões por função. As recomendações e impactos estão em [docs/aws-deployment.md](docs/aws-deployment.md). Proteja parâmetros e arquivos locais de configuração e não publique endpoints privados nem identificadores de recursos reais.

## 19. Custos

Não há estimativa de custo incluída nem recursos de AWS Budgets criados pelo template. O custo depende da região, uso do Aurora DSQL, execuções de Step Functions e Lambda, Scheduler e armazenamento/ingestão de logs. Franquias e créditos variam por conta e podem mudar: consulte preços e elegibilidade atuais da AWS, monitore o consumo e configure alertas de orçamento antes de implantar. Não há promessa de execução gratuita.

## 20. Limitações conhecidas

- O módulo de regras de qualidade e os contratos `QualityReport`/`ExtractionManifest` existem e têm testes, mas não estão conectados ao fluxo implantado.
- A limpeza do staging não é executada automaticamente.
- `analytics.dim_calendario.is_dia_util_aprox` considera dias de segunda a sexta e não incorpora feriados.
- O template cria o Scheduler desabilitado e não inclui alarmes, retenção customizada de logs, orçamentos ou cluster DSQL.
- A disponibilidade e o formato das APIs do BCB são dependências externas.

## Resultado inicial informado

Na primeira execução real na AWS, foi informado o processamento bem-sucedido de 7 execuções SGS e 1 Focus: 1.594 linhas lidas, 1.598 gravadas, sem erros de publicação e sem runs sem correspondência no staging. Este é o resultado reportado para aquela execução, não uma garantia de resultados futuros.

## Documentação técnica

- [Arquitetura e fluxo](docs/architecture.md)
- [Schemas e modelo de dados](docs/data-model.md)
- [Build e implantação AWS](docs/aws-deployment.md)
- [Operação e troubleshooting](docs/operations.md)
