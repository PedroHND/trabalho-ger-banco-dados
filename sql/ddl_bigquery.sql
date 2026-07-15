-- ============================================================================
-- Data Mart Dengue - DDL para BigQuery (esquema estrela)
-- Dataset: dengue_dw_gold
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS `dengue_dw_gold`
OPTIONS (location = 'southamerica-east1');

-- ---------------------------------------------------------------------------
-- DIM_TEMPO
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `dengue_dw_gold.dim_tempo` (
  sk_tempo               INT64      NOT NULL,
  data_notificacao        DATE       NOT NULL,
  ano                     INT64      NOT NULL,
  mes                     INT64      NOT NULL,
  semana_epidemiologica   INT64,
  estacao                 STRING
)
CLUSTER BY ano, mes;

-- ---------------------------------------------------------------------------
-- DIM_LOCAL
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `dengue_dw_gold.dim_local` (
  sk_local        INT64   NOT NULL,
  cod_municipio   STRING  NOT NULL,
  nome_municipio  STRING,
  regiao_saude    STRING
);

-- ---------------------------------------------------------------------------
-- DIM_PACIENTE
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `dengue_dw_gold.dim_paciente` (
  sk_paciente    INT64   NOT NULL,
  faixa_etaria   STRING,
  sexo           STRING,
  raca_cor       STRING
);

-- ---------------------------------------------------------------------------
-- DIM_CLASSIFICACAO
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `dengue_dw_gold.dim_classificacao` (
  sk_classificacao        INT64   NOT NULL,
  gravidade               STRING,
  criterio_confirmacao    STRING,
  evolucao_caso           STRING,
  sorotipo                STRING,
  internacao              STRING
);

-- ---------------------------------------------------------------------------
-- FATO_DENGUE
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE `dengue_dw_gold.fato_dengue` (
  sk_tempo              INT64   NOT NULL,
  sk_local              INT64   NOT NULL,
  sk_paciente           INT64   NOT NULL,
  sk_classificacao      INT64   NOT NULL,
  qtd_casos             INT64,
  qtd_obitos            INT64,
  qtd_internacoes       INT64,
  taxa_incidencia_100k  FLOAT64
)
PARTITION BY RANGE_BUCKET(sk_tempo, GENERATE_ARRAY(1, 5000, 1))
CLUSTER BY sk_local, sk_paciente;

-- ---------------------------------------------------------------------------
-- Exemplo de carga (a partir de arquivos no Cloud Storage, formato CSV/Parquet)
-- Ajuste os caminhos gs:// conforme seu bucket definido no Terraform.
-- ---------------------------------------------------------------------------
-- LOAD DATA OVERWRITE `dengue_dw_gold.dim_tempo`
-- FROM FILES (format = 'CSV', uris = ['gs://SEU_BUCKET/gold/dim_tempo.csv'], skip_leading_rows = 1);
--
-- LOAD DATA OVERWRITE `dengue_dw_gold.dim_local`
-- FROM FILES (format = 'CSV', uris = ['gs://SEU_BUCKET/gold/dim_local.csv'], skip_leading_rows = 1);
--
-- LOAD DATA OVERWRITE `dengue_dw_gold.dim_paciente`
-- FROM FILES (format = 'CSV', uris = ['gs://SEU_BUCKET/gold/dim_paciente.csv'], skip_leading_rows = 1);
--
-- LOAD DATA OVERWRITE `dengue_dw_gold.dim_classificacao`
-- FROM FILES (format = 'CSV', uris = ['gs://SEU_BUCKET/gold/dim_classificacao.csv'], skip_leading_rows = 1);
--
-- LOAD DATA OVERWRITE `dengue_dw_gold.fato_dengue`
-- FROM FILES (format = 'CSV', uris = ['gs://SEU_BUCKET/gold/fato_dengue.csv'], skip_leading_rows = 1);


-- ============================================================================
-- Queries de exemplo para os 5 dashboards propostos
-- ============================================================================

-- 1) Série histórica de casos por ano/mês
-- SELECT t.ano, t.mes, SUM(f.qtd_casos) AS total_casos
-- FROM dengue_dw_gold.fato_dengue f
-- JOIN dengue_dw_gold.dim_tempo t USING (sk_tempo)
-- GROUP BY t.ano, t.mes
-- ORDER BY t.ano, t.mes;

-- 2) Taxa de incidência por município (mapa)
-- SELECT l.nome_municipio, t.ano, AVG(f.taxa_incidencia_100k) AS taxa_media
-- FROM dengue_dw_gold.fato_dengue f
-- JOIN dengue_dw_gold.dim_local l USING (sk_local)
-- JOIN dengue_dw_gold.dim_tempo t USING (sk_tempo)
-- GROUP BY l.nome_municipio, t.ano;

-- 3) Sazonalidade (heatmap mês x ano)
-- SELECT t.ano, t.mes, SUM(f.qtd_casos) AS total_casos
-- FROM dengue_dw_gold.fato_dengue f
-- JOIN dengue_dw_gold.dim_tempo t USING (sk_tempo)
-- GROUP BY t.ano, t.mes;

-- 4) Perfil demográfico
-- SELECT p.faixa_etaria, p.sexo, SUM(f.qtd_casos) AS total_casos
-- FROM dengue_dw_gold.fato_dengue f
-- JOIN dengue_dw_gold.dim_paciente p USING (sk_paciente)
-- GROUP BY p.faixa_etaria, p.sexo;

-- 5) Gravidade e letalidade
-- SELECT c.gravidade, SUM(f.qtd_casos) AS total_casos, SUM(f.qtd_obitos) AS total_obitos,
--        SAFE_DIVIDE(SUM(f.qtd_obitos), SUM(f.qtd_casos)) * 100 AS letalidade_pct
-- FROM dengue_dw_gold.fato_dengue f
-- JOIN dengue_dw_gold.dim_classificacao c USING (sk_classificacao)
-- GROUP BY c.gravidade;
