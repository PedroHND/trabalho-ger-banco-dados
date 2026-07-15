terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

variable "project_id" {
  description = "ID do projeto GCP"
  type        = string
}

variable "region" {
  description = "Região do GCP"
  type        = string
  default     = "southamerica-east1"
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# -----------------------------------------------------------------------------
# Cloud Storage: camadas Raw / Bronze / Silver / Gold do medallion architecture
# -----------------------------------------------------------------------------
resource "google_storage_bucket" "dengue_dw" {
  name                        = "${var.project_id}-dengue-dw"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true

  lifecycle_rule {
    condition {
      age = 365
    }
    action {
      type = "Delete"
    }
  }
}

# pastas lógicas (raw, bronze, silver, gold) via objetos-marcador
resource "google_storage_bucket_object" "layers" {
  for_each = toset(["raw/", "bronze/", "silver/", "gold/"])
  name     = each.value
  bucket   = google_storage_bucket.dengue_dw.name
  content  = " "
}

# -----------------------------------------------------------------------------
# BigQuery: dataset do Data Mart (camada Gold)
# -----------------------------------------------------------------------------
resource "google_bigquery_dataset" "dengue_dw_gold" {
  dataset_id  = "dengue_dw_gold"
  location    = var.region
  description = "Data Mart Dengue - Trabalho de Integração de Dados (COM11014)"
}

resource "google_bigquery_table" "dim_tempo" {
  dataset_id = google_bigquery_dataset.dengue_dw_gold.dataset_id
  table_id   = "dim_tempo"
  deletion_protection = false

  schema = jsonencode([
    { name = "sk_tempo", type = "INT64", mode = "REQUIRED" },
    { name = "data_notificacao", type = "DATE", mode = "REQUIRED" },
    { name = "ano", type = "INT64", mode = "REQUIRED" },
    { name = "mes", type = "INT64", mode = "REQUIRED" },
    { name = "semana_epidemiologica", type = "INT64" },
    { name = "estacao", type = "STRING" },
  ])
}

resource "google_bigquery_table" "dim_local" {
  dataset_id = google_bigquery_dataset.dengue_dw_gold.dataset_id
  table_id   = "dim_local"
  deletion_protection = false

  schema = jsonencode([
    { name = "sk_local", type = "INT64", mode = "REQUIRED" },
    { name = "cod_municipio", type = "STRING", mode = "REQUIRED" },
    { name = "nome_municipio", type = "STRING" },
    { name = "regiao_saude", type = "STRING" },
  ])
}

resource "google_bigquery_table" "dim_paciente" {
  dataset_id = google_bigquery_dataset.dengue_dw_gold.dataset_id
  table_id   = "dim_paciente"
  deletion_protection = false

  schema = jsonencode([
    { name = "sk_paciente", type = "INT64", mode = "REQUIRED" },
    { name = "faixa_etaria", type = "STRING" },
    { name = "sexo", type = "STRING" },
    { name = "raca_cor", type = "STRING" },
  ])
}

resource "google_bigquery_table" "dim_classificacao" {
  dataset_id = google_bigquery_dataset.dengue_dw_gold.dataset_id
  table_id   = "dim_classificacao"
  deletion_protection = false

  schema = jsonencode([
    { name = "sk_classificacao", type = "INT64", mode = "REQUIRED" },
    { name = "gravidade", type = "STRING" },
    { name = "criterio_confirmacao", type = "STRING" },
    { name = "evolucao_caso", type = "STRING" },
    { name = "sorotipo", type = "STRING" },
    { name = "internacao", type = "STRING" },
  ])
}

resource "google_bigquery_table" "fato_dengue" {
  dataset_id = google_bigquery_dataset.dengue_dw_gold.dataset_id
  table_id   = "fato_dengue"
  deletion_protection = false

  schema = jsonencode([
    { name = "sk_tempo", type = "INT64", mode = "REQUIRED" },
    { name = "sk_local", type = "INT64", mode = "REQUIRED" },
    { name = "sk_paciente", type = "INT64", mode = "REQUIRED" },
    { name = "sk_classificacao", type = "INT64", mode = "REQUIRED" },
    { name = "qtd_casos", type = "INT64" },
    { name = "qtd_obitos", type = "INT64" },
    { name = "qtd_internacoes", type = "INT64" },
    { name = "taxa_incidencia_100k", type = "FLOAT64" },
  ])

  clustering = ["sk_local", "sk_paciente"]
}

output "bucket_name" {
  value = google_storage_bucket.dengue_dw.name
}

output "bigquery_dataset" {
  value = google_bigquery_dataset.dengue_dw_gold.dataset_id
}
