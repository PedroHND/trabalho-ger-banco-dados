# Requisitos do Sistema de Apoio à Decisão (SAD) — Dengue

## 1. Contexto e motivação
A dengue é uma arbovirose de notificação compulsória com forte sazonalidade e
grande variação regional de incidência. Gestores de saúde pública precisam de
visão consolidada e histórica para: antecipar picos sazonais, direcionar
recursos de combate ao vetor, e avaliar gravidade/letalidade dos casos.

## 2. Bases de dados utilizadas
| Base | Fonte | Papel no modelo | Período |
|---|---|---|---|
| SINAN Dengue | SUS/DATASUS | Base principal (fato) | 2015–2024 (10 anos) |
| Estimativas de população por município | IBGE (SIDRA, tabela 6579) | Base secundária, usada para cálculo de taxa de incidência | 2015–2024 |

## 3. Necessidades executivas (requisitos funcionais)
| # | Necessidade | Pergunta de negócio | Dimensões envolvidas |
|---|---|---|---|
| RF01 | Monitorar série histórica | Como evoluiu o número de casos ao longo dos anos/meses? | Tempo |
| RF02 | Identificar hotspots geográficos | Quais municípios/regiões de saúde têm maior incidência? | Local |
| RF03 | Calcular taxa de incidência | Qual a taxa de casos por 100 mil habitantes, por município e ano? | Local, Tempo, População |
| RF04 | Analisar perfil demográfico | Quais faixas etárias, sexo e raça/cor são mais afetados? | Paciente |
| RF05 | Avaliar sazonalidade | Em quais meses/estações do ano os casos se concentram? | Tempo |
| RF06 | Avaliar gravidade e letalidade | Qual a proporção de casos graves, internações e óbitos? | Classificação |
| RF07 | Comparar anos epidêmicos vs. não epidêmicos | Como se comportam os indicadores em anos de epidemia? | Tempo, Local |

## 4. Requisitos não funcionais
- Dados atualizáveis periodicamente (nova carga anual/mensal via ETL).
- Modelo dimensional deve suportar consultas de agregação rápidas (grão diário/mensal).
- Rastreabilidade: manter camada Silver "full" com registros descartados para auditoria.

## 5. Indicadores (KPIs) do Data Mart
- Total de casos confirmados (por período/local/perfil).
- Taxa de incidência por 100 mil habitantes.
- Percentual de casos graves.
- Taxa de letalidade (óbitos / casos confirmados).
- Percentual de casos hospitalizados.
