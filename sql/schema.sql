-- Aurora DSQL / database: postgres
-- Execute CADA comando abaixo em uma transação separada.
-- Nunca agrupe dois comandos DDL na mesma transação.
-- DDL e DML devem permanecer em transações distintas.

CREATE SCHEMA IF NOT EXISTS staging;

CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS staging.ingestion_run (
    run_id UUID PRIMARY KEY,
    source_name VARCHAR(40) NOT NULL,
    source_series_id VARCHAR(80) NOT NULL,
    window_start DATE,
    window_end DATE,
    status VARCHAR(20) NOT NULL,
    rows_extracted BIGINT NOT NULL DEFAULT 0,
    rows_validated BIGINT NOT NULL DEFAULT 0,
    rows_rejected BIGINT NOT NULL DEFAULT 0,
    payload_hash VARCHAR(64),
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    error_message VARCHAR(2000),
    metadata JSONB
);

CREATE TABLE IF NOT EXISTS staging.sgs_observation (
    run_id UUID NOT NULL,
    source_series_id VARCHAR(20) NOT NULL,
    data_ref DATE NOT NULL,
    valor NUMERIC(18,6) NOT NULL,
    valor_origem VARCHAR(100),
    source_hash VARCHAR(64) NOT NULL,
    extracted_at TIMESTAMPTZ NOT NULL,
    source_payload JSONB,
    PRIMARY KEY (run_id, source_series_id, data_ref)
);

CREATE TABLE IF NOT EXISTS staging.focus_observation (
    run_id UUID NOT NULL,
    indicador VARCHAR(80) NOT NULL,
    data_pesquisa DATE NOT NULL,
    data_referencia_ano INTEGER NOT NULL,
    base_calculo SMALLINT NOT NULL,
    media NUMERIC(18,6),
    mediana NUMERIC(18,6),
    desvio_padrao NUMERIC(18,6),
    minimo NUMERIC(18,6),
    maximo NUMERIC(18,6),
    numero_respondentes INTEGER,
    source_hash VARCHAR(64) NOT NULL,
    extracted_at TIMESTAMPTZ NOT NULL,
    source_payload JSONB,
    PRIMARY KEY (run_id, indicador, data_pesquisa, data_referencia_ano, base_calculo)
);

CREATE TABLE IF NOT EXISTS analytics.dim_serie (
    codigo_serie VARCHAR(20) PRIMARY KEY,
    fonte VARCHAR(30) NOT NULL,
    nome VARCHAR(160) NOT NULL,
    periodicidade VARCHAR(15) NOT NULL,
    unidade VARCHAR(60) NOT NULL,
    categoria VARCHAR(60) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_calendario (
    data_ref DATE PRIMARY KEY,
    ano SMALLINT NOT NULL,
    trimestre SMALLINT NOT NULL,
    mes SMALLINT NOT NULL,
    dia_semana SMALLINT NOT NULL,
    is_dia_util_aprox BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.fato_indicador_macro (
    codigo_serie VARCHAR(20) NOT NULL,
    data_ref DATE NOT NULL,
    valor NUMERIC(18,6) NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    run_id UUID NOT NULL,
    PRIMARY KEY (codigo_serie, data_ref)
);

CREATE TABLE IF NOT EXISTS analytics.fato_expectativa_focus (
    indicador VARCHAR(80) NOT NULL,
    data_pesquisa DATE NOT NULL,
    data_referencia_ano INTEGER NOT NULL,
    base_calculo SMALLINT NOT NULL,
    media NUMERIC(18,6),
    mediana NUMERIC(18,6),
    desvio_padrao NUMERIC(18,6),
    minimo NUMERIC(18,6),
    maximo NUMERIC(18,6),
    numero_respondentes INTEGER,
    ingested_at TIMESTAMPTZ NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    run_id UUID NOT NULL,
    PRIMARY KEY (indicador, data_pesquisa, data_referencia_ano, base_calculo)
);

CREATE TABLE IF NOT EXISTS analytics.fato_indicador_anual (
    codigo_serie VARCHAR(20) NOT NULL,
    ano SMALLINT NOT NULL,
    valor_anual NUMERIC(18,6) NOT NULL,
    composition_method VARCHAR(40) NOT NULL,
    months_included SMALLINT NOT NULL,
    calculated_at TIMESTAMPTZ NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    run_id UUID NOT NULL,
    PRIMARY KEY (codigo_serie, ano)
);

CREATE TABLE IF NOT EXISTS analytics.fato_execucao_pipeline (
    run_id UUID PRIMARY KEY,
    source_name VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL,
    rows_read BIGINT NOT NULL DEFAULT 0,
    rows_upserted BIGINT NOT NULL DEFAULT 0,
    duration_ms BIGINT,
    error_message VARCHAR(2000),
    executed_at TIMESTAMPTZ NOT NULL
);

-- Índices opcionais: executar cada CREATE INDEX em transação separada.
CREATE INDEX ASYNC IF NOT EXISTS idx_macro_reference_date
    ON analytics.fato_indicador_macro (data_ref);

CREATE INDEX ASYNC IF NOT EXISTS idx_focus_survey_date
    ON analytics.fato_expectativa_focus (data_pesquisa);
