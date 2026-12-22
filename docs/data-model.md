# Modelo de dados

O DDL de referência está em [../sql/schema.sql](../sql/schema.sql). Ele cria os schemas `staging` e `analytics`, as tabelas e dois índices opcionais assíncronos no Aurora DSQL. O arquivo não declara views nem foreign keys.

## Staging

| Tabela | Finalidade | Chave primária |
|---|---|---|
| `staging.ingestion_run` | Metadados, status, janela, contagens, hash e erro de cada run | `run_id` |
| `staging.sgs_observation` | Observações SGS normalizadas e payload de origem opcional | `run_id`, `source_series_id`, `data_ref` |
| `staging.focus_observation` | Estatísticas Focus por indicador, pesquisa, ano de referência e base | `run_id`, `indicador`, `data_pesquisa`, `data_referencia_ano`, `base_calculo` |

`run_id` liga logicamente as observações ao registro de execução. Os estados definidos no código incluem `RUNNING`, `STAGED`, `EMPTY` e `FAILED`. `source_hash` e `payload_hash` são hashes SHA-256; `source_payload` e `metadata` preservam JSONB opcional.

## Analytics

| Tabela | Granularidade / chave primária | Conteúdo |
|---|---|---|
| `analytics.dim_serie` | `codigo_serie` | Metadados das sete séries SGS conhecidas pelo publicador |
| `analytics.dim_calendario` | `data_ref` | Atributos de ano, trimestre, mês e dia da semana; `is_dia_util_aprox` é apenas uma aproximação de dia útil |
| `analytics.fato_indicador_macro` | `codigo_serie`, `data_ref` | Valor observado, hash e run de origem |
| `analytics.fato_expectativa_focus` | `indicador`, `data_pesquisa`, `data_referencia_ano`, `base_calculo` | Média, mediana, dispersão, mínimo/máximo e respondentes, quando disponíveis |
| `analytics.fato_indicador_anual` | `codigo_serie`, `ano` | IPCA/IGP-M compostos e PIB anual reportado pela fonte |
| `analytics.fato_execucao_pipeline` | `run_id` | Status, linhas lidas e gravadas, duração e horário de publicação |

## Relacionamentos lógicos

- `codigo_serie` relaciona conceitualmente `dim_serie` com os fatos macro e anual.
- `data_ref` relaciona conceitualmente `dim_calendario` ao fato macro.
- `run_id` fornece rastreabilidade entre o registro de staging, as linhas publicadas e a auditoria.
- As tabelas Focus são identificadas por suas próprias chaves de negócio.

Esses relacionamentos não são enforced por foreign keys. A integridade depende das validações da aplicação e das chaves primárias.

## Regras de publicação

- SGS: publica valores por série e data, deduplicando por essas colunas e mantendo a linha com `extracted_at` mais recente.
- Focus: publica por indicador, data de pesquisa, ano de referência e base de cálculo, mantendo a extração mais recente.
- Calendário: recebe as datas presentes nos dados SGS e Focus selecionados para publicação.
- IPCA e IGP-M: somente anos com os 12 meses são publicados; a taxa anual é composta geometricamente.
- PIB real (SGS 7326): o valor anual reportado é preservado sem recomposição.
- Auditoria: registra contagens e status por `run_id`; a lógica distingue execuções publicadas, superseded e vazias.

Os índices `idx_macro_reference_date` e `idx_focus_survey_date` são declarados como `CREATE INDEX ASYNC` no DDL e podem continuar a construção em segundo plano.
