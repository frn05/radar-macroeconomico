# Operação e troubleshooting

## Acompanhamento

- Use o histórico da execução Standard da Step Functions para identificar branch e estado que falharam.
- Consulte os CloudWatch Logs das Lambdas SGS, Focus e Publish para mensagens, contagens e exceções.
- No banco, use `staging.ingestion_run` para status, janelas, contagens, `payload_hash`, início/fim e erro.
- Consulte `analytics.fato_execucao_pipeline` para status e contagens resultantes da publicação.
- `scripts/check_dsql_connection.py`, `scripts/inspect_analytics.py`, `scripts/inspect_analytics_keys.py`, `scripts/inspect_ingestion_run.py` e `scripts/verify_final_data.py` são utilitários de consulta; requerem conectividade e permissões DSQL.

O template não provisiona alarmes, dashboards nem retenção customizada para CloudWatch Logs. Configure monitoramento e retenção de acordo com os requisitos do ambiente antes da operação contínua.

## Diagnóstico por etapa

| Sintoma | Verificação |
|---|---|
| Falha de consulta BCB | Verifique conectividade externa, resposta OData, timeout e eventual limitação da API. `python scripts\test_bcb_apis.py --source all` consulta APIs públicas e não grava no DSQL. |
| Run `FAILED` | Examine `error_message` e logs da Lambda correspondente; staging parcial é mantido para análise. |
| Lambda Publish rejeita o evento | Confira que existem exatamente os resultados SGS e Focus, sete `run_ids` SGS, um Focus, contagens esperadas e UUIDs válidos. |
| Nenhuma linha publicada para um run | Compare os `run_ids` recebidos com `staging.ingestion_run` e as tabelas de observação; confirme que o status é elegível para publicação. |
| Tentativas DSQL falham | Verifique região, hostname, identidade IAM, permissão de conexão, disponibilidade do cluster e erros SQLSTATE nos logs. |
| Fatos anuais ausentes | IPCA/IGP-M exigem 12 meses no ano; revise a janela e as observações mensais disponíveis. |
| Alerta de schedule não dispara | Confira o estado do recurso (o template começa `DISABLED`), expressão UTC, role de execução e histórico da Step Functions. |

## Scripts e impacto

Leia o código antes de executar qualquer script contra uma conta AWS ou banco compartilhado:

- **Somente APIs públicas:** `scripts/test_bcb_apis.py` consulta os clientes OData usados pela ingestão; `scripts/discover_sgs_odata.py` consulta e imprime o documento OpenAPI. `scripts/smoke_test.py` usa o endpoint REST/JSON antigo do SGS e não valida o caminho OData usado pelo pipeline.
- **Leitura DSQL:** `scripts/check_dsql_connection.py`, `scripts/inspect_analytics.py`, `scripts/inspect_analytics_keys.py`, `scripts/inspect_ingestion_run.py`, `scripts/validate_schema.py` e `scripts/verify_final_data.py`.
- **Alteração de schema:** `scripts/apply_schema.py` executa comandos DDL em sequência com autocommit; valide e aprove cada mudança antes de usá-lo.
- **Escrita/publicação:** `scripts/run_full_ingestion.py`, `scripts/publish_analytics.py` e `scripts/recover_failed_sgs.py` podem inserir ou atualizar dados de staging/analytics.
- **Escrita seguida de limpeza:** `scripts/smoke_test_dsql.py`, `scripts/smoke_test_repository.py`, `scripts/test_all_sgs_ingestion.py`, `scripts/test_dsql_idempotency.py`, `scripts/test_focus_ingestion.py` e `scripts/test_sgs_ingestion.py` executam operações de escrita e limpeza no banco.

Os scripts de integração não fazem parte da suíte `pytest` e não foram executados nesta auditoria. As rotinas de teste com limpeza devem ser executadas somente em ambiente autorizado; confirme o cleanup após interrupções inesperadas.

## SQL de inspeção

Exemplos somente de leitura:

```sql
SELECT status, COUNT(*)
FROM staging.ingestion_run
GROUP BY status
ORDER BY status;

SELECT source_name, status, COUNT(*), SUM(rows_read), SUM(rows_upserted)
FROM analytics.fato_execucao_pipeline
GROUP BY source_name, status
ORDER BY source_name, status;
```

## Retenção e limpeza

Runs bem-sucedidos e com falha permanecem no staging. `radar.staging_cleanup.delete_run` permite apagar observações de um run em lotes, mas não é invocado automaticamente e não apaga o registro em `staging.ingestion_run`. Não execute limpeza manual sem identificar o run e validar impacto, autorização e política de retenção.

## Custos

O template não cria AWS Budgets nem alarmes de custo. Acompanhe consumo DSQL, Lambda, Step Functions, Scheduler e CloudWatch; confirme preços e créditos aplicáveis à conta e configure alertas por canal administrativo.
