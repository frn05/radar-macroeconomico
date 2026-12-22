# Arquitetura e fluxo de execução

## Componentes

- **Amazon EventBridge Scheduler:** inicia diariamente a máquina de estados.
- **AWS Step Functions (Standard):** executa as duas ingestões em paralelo e chama a publicação após o retorno de ambas.
- **Lambda SGS:** consulta as sete séries do SGS OData, normaliza observações e grava runs SGS no staging.
- **Lambda Focus:** consulta os cinco indicadores anuais do Focus OData, normaliza e grava um run Focus no staging.
- **Lambda Publish:** valida a estrutura do resultado da máquina, recebe os oito `run_ids` e publica somente esses runs.
- **Aurora DSQL:** mantém os schemas persistentes `staging` e `analytics`.
- **CloudWatch:** recebe logs de execução das Lambdas; Step Functions mantém o histórico das execuções Standard.

O template SAM define as funções, integrações, permissões e o Scheduler. O cluster DSQL é externo ao template. Não há bucket S3, dashboard ou camada de visualização no fluxo implementado.

## Sequência

1. O Scheduler inicia a Step Functions com `{}`.
2. A máquina dispara duas invocações Lambda `RequestResponse` por meio da integração `lambda:invoke`, uma por branch paralelo.
3. A Lambda SGS consulta as séries `12`, `432`, `1`, `10813`, `433`, `189` e `7326`. Os períodos de lookback são, respectivamente, 30 dias para séries diárias, 800 dias para as mensais e 1.100 dias para a série anual.
4. A Lambda Focus consulta IPCA, IGP-M, Selic, Câmbio e PIB Total, usando `baseCalculo=0` e janela de 90 dias.
5. Cada run é inicialmente registrado como `RUNNING`, recebe as linhas normalizadas em lotes e termina como `STAGED` ou `EMPTY`; falhas registradas ficam como `FAILED`.
6. Cada Lambda de ingestão retorna fonte, data de referência, identificadores de runs e uma contagem de itens processados. Os registros completos ficam no banco, não no estado da Step Functions.
7. Após o sucesso dos dois branches, a Lambda Publish verifica fontes, quantidades e UUIDs e publica os IDs recebidos.
8. A publicação carrega os dados do staging, deduplica por chave natural mantendo a observação com extração mais recente e faz upserts no schema `analytics`.

## Comportamento em falhas

Uma falha de série SGS causa falha na Lambda SGS; uma falha de branch impede a transição até publicação. Dados já gravados no staging não são removidos automaticamente. A Step Functions não declara estados `Retry` ou `Catch` no ASL atual. O código de acesso HTTP e a camada de transações fazem retries limitados para as classes de falha transitória implementadas.

## Contratos entre componentes

O resultado de cada ingestão contém `source`, `reference_date`, `run_ids` e a contagem (`series_processed` ou `indicators_processed`). A Step Functions reúne os dois resultados em `ingestion_results`, que é o campo esperado pela Lambda Publish. A Lambda Publish rejeita resultados com fontes, UUIDs ou contagens incorretos.

Os contratos Pydantic `ExtractionManifest` e `QualityReport` não são o contrato atualmente trafegado pela Step Functions. São modelos testados, mas não estão conectados ao fluxo implantado.

## Persistência e consistência

O staging mantém dados completos da fonte, hash SHA-256 e `run_id` por linha. Escritas são feitas em lotes de até 500 por padrão, limitados no repositório a 1.000 linhas e 8 MiB estimados por lote. Transações DSQL podem ser repetidas até cinco vezes em falhas transitórias configuradas. A camada analítica usa upserts por chaves primárias do schema, tornando a republicação compatível com as chaves já existentes.

## Qualidade e limpeza

`radar.quality` calcula outliers e defasagem por série, mas não é invocado pela ingestão ou publicação atual. `radar.staging_cleanup` contém uma rotina de exclusão por lotes, mas ela não é chamada pelo fluxo Lambda nem por um agendamento. Não assuma execução de quality gates ou limpeza automática.
