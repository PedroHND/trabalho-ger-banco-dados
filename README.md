# Data Mart Dengue — Trabalho de Integração de Dados (COM11014, UFES)

Sistema de Apoio à Decisão para vigilância epidemiológica de dengue, integrando
dados do **SINAN/SUS** (notificações de dengue) e **IBGE** (população por
município/ano), seguindo arquitetura em camadas (medallion: Raw → Bronze →
Silver → Gold).

## Estrutura do projeto

```
dengue_dw/
├── src/
│   ├── 00_generate_sample_raw.py   # gera dados SINTÉTICOS p/ testar o pipeline
│   ├── 01_extract_real_data.py    # extração REAL (PySUS + API SIDRA/IBGE)
│   ├── 02_bronze_to_silver.py     # limpeza e padronização
│   ├── 03_silver_to_gold.py       # construção do modelo estrela
│   └── run_pipeline.py            # orquestra bronze->silver->gold
├── webapp/                         # dashboard web (Flask + Plotly)
│   ├── app.py
│   ├── templates/
│   ├── requirements.txt
│   └── Dockerfile
├── sql/
│   └── ddl_bigquery.sql           # DDL do Data Mart + queries dos 5 dashboards
├── terraform/
│   └── main.tf                    # provisiona GCS + BigQuery no GCP
├── docs/
│   └── requisitos_sad.md          # requisitos do SAD (item 2 do enunciado)
├── docker-compose.yml              # sobe pipeline + dashboard web juntos
└── data/
    ├── bronze/   # dados brutos (com schema padronizado)
    ├── silver/   # dados limpos
    └── gold/     # modelo dimensional (star schema) pronto p/ BI
```

## Como rodar

### Via Docker (recomendado — sobe o pipeline E o dashboard web)

Pré-requisito: [Docker Desktop](https://www.docker.com/products/docker-desktop/) instalado.

```bash
docker compose up --build
```

Isso builda e roda dois containers: `pipeline` (gera os dados sintéticos e
monta o modelo Gold) e `web` (serve o dashboard). Depois de subir, acesse:

```
http://localhost:5000
```

Você verá os 5 dashboards direto no navegador, sem precisar de Power BI,
Looker Studio ou qualquer ferramenta externa.

Para rodar com dados **reais** (precisa de internet liberada pro DATASUS/IBGE),
edite `MODE=sample` para `MODE=real` no `docker-compose.yml` e rode de novo:
```bash
docker compose up --build
```

**Sobre a extração real:** a versão real publicada no PyPI é a `pysus==0.11.0`
(não existe `2.7.0` — isso estava incorreto numa versão anterior deste
README). Confirmamos a API correta inspecionando o código-fonte do pacote
diretamente:
```python
from pysus.ftp.databases.sinan import SINAN
db = SINAN().load()
arquivos = db.get_files(dis_code="DENG", year=anos)
dados = db.download(arquivos)
df = dados.to_dataframe()  # ou concat se vier uma lista de arquivos
```
**Importante:** o SINAN não tem filtro de UF/estado na consulta ao FTP — os
arquivos `.dbc` são nacionais (um por doença/ano). Não existe combinação de
parâmetros que baixe só um estado direto do servidor. Por isso o pipeline
baixa o(s) ano(s) pedido(s) para o Brasil inteiro e filtra por UF localmente
em `01_extract_real_data.py`, usando os 2 primeiros dígitos do código IBGE
do município. Isso significa que anos de epidemia grande (ex: 2024, recorde
histórico) trazem o arquivo nacional inteiro pra memória antes do filtro —
se faltar RAM, reduza `ANO_INICIO`/`ANO_FIM` para testar com menos anos por vez.

Se faltar memória:
- Reduza `ANO_INICIO`/`ANO_FIM` no `docker-compose.yml` pra testar com menos anos por vez.
- Aumente a RAM do Docker Desktop em **Settings → Resources → Memory** (recomendado 6GB+).

Para abrir um shell dentro do container do pipeline (debug):
```bash
docker run --rm -it -v "$(pwd)/data:/app/data" --entrypoint bash dengue-dw:latest
```

### Sem Docker (Python local)

**1. Pipeline (gerar os dados):**
```bash
pip install -r requirements.txt
python src/00_generate_sample_raw.py    # ou 01_extract_real_data.py p/ dados reais
python src/run_pipeline.py
```

**2. Dashboard web:**
```bash
cd webapp
pip install -r requirements.txt
GOLD_DIR=../data/gold python app.py
```
Acesse `http://localhost:5000`.

### O que aparece no dashboard
1. Série histórica de casos confirmados (mês a mês)
2. Taxa de incidência por 100 mil habitantes, por município/ano
3. Sazonalidade — heatmap mês x ano
4. Perfil demográfico (faixa etária x sexo)
5. Casos por gravidade, com % de letalidade

Mais 4 KPIs no topo: total de casos, óbitos, internações e municípios cobertos.

### 3. Subir infraestrutura no GCP (opcional)
```bash
cd terraform
terraform init
terraform apply -var="project_id=SEU_PROJETO_GCP"
```
Depois, suba os CSVs de `data/gold/` para o bucket criado (`gs://SEU_PROJETO-dengue-dw/gold/`)
e rode os `LOAD DATA` comentados no final de `sql/ddl_bigquery.sql`.

### 4. Conectar ao BI (alternativa ao dashboard web)
Conecte o **Looker Studio** (ou Power BI) diretamente ao dataset
`dengue_dw_gold` no BigQuery, usando as tabelas `fato_dengue` + dimensões.
As 5 queries de exemplo para os dashboards já estão em `sql/ddl_bigquery.sql`.


## Modelo dimensional (resumo)

```
                 DIM_TEMPO
                     |
DIM_PACIENTE ---- FATO_DENGUE ---- DIM_LOCAL
                     |
              DIM_CLASSIFICACAO
```

**Fato:** `qtd_casos`, `qtd_obitos`, `qtd_internacoes`, `taxa_incidencia_100k`

## Observação sobre os dados de teste
Os arquivos gerados por `00_generate_sample_raw.py` são **sintéticos**
(estatisticamente plausíveis, com sazonalidade e anos de epidemia simulados),
criados apenas para validar a lógica do pipeline sem depender de acesso à
internet do DATASUS/IBGE. Para o trabalho valendo nota, troque pela extração
real (`01_extract_real_data.py`), que já está pronta e usa as fontes oficiais.
