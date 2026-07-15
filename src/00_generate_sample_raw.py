"""
00_generate_sample_raw.py
--------------------------------
Gera dados SINTÉTICOS que imitam a estrutura real do SINAN (Dengue) e da
população do IBGE, para permitir testar o pipeline Bronze -> Silver -> Gold
em um ambiente sem acesso à internet do DATASUS/IBGE.

Em produção (seu ambiente com internet liberado), substitua este script pelo
01_extract_real_data.py, que baixa os dados de verdade via PySUS + API SIDRA.

Escopo escolhido: municípios do Espírito Santo, 2015-2024 (10 anos),
o que já atende ao requisito mínimo de 10 anos do enunciado.
"""

import random
import os
import numpy as np
import pandas as pd

random.seed(42)
np.random.seed(42)

BRONZE = os.environ.get("BRONZE_DIR", "data/bronze")
os.makedirs(BRONZE, exist_ok=True)

# ---------------------------------------------------------------------------
# 1. Dimensão auxiliar: municípios do ES (códigos IBGE reais, conferidos em
#    cidades.ibge.gov.br / pt.wikipedia.org - Lista de municípios do ES)
# ---------------------------------------------------------------------------
MUNICIPIOS_ES = [
    {"cod_municipio": "3200201", "nome_municipio": "Alegre", "regiao_saude": "Sul"},
    {"cod_municipio": "3201209", "nome_municipio": "Cachoeiro de Itapemirim", "regiao_saude": "Sul"},
    {"cod_municipio": "3201506", "nome_municipio": "Colatina", "regiao_saude": "Noroeste"},
    {"cod_municipio": "3201902", "nome_municipio": "Domingos Martins", "regiao_saude": "Central Serrana"},
    {"cod_municipio": "3202405", "nome_municipio": "Guarapari", "regiao_saude": "Metropolitana"},
    {"cod_municipio": "3203205", "nome_municipio": "Linhares", "regiao_saude": "Norte"},
    {"cod_municipio": "3204906", "nome_municipio": "São Mateus", "regiao_saude": "Norte"},
    {"cod_municipio": "3205002", "nome_municipio": "Serra", "regiao_saude": "Metropolitana"},
    {"cod_municipio": "3205200", "nome_municipio": "Vila Velha", "regiao_saude": "Metropolitana"},
    {"cod_municipio": "3205309", "nome_municipio": "Vitória", "regiao_saude": "Metropolitana"},
]

FAIXAS_ETARIAS = ["0-9", "10-19", "20-29", "30-39", "40-49", "50-59", "60-69", "70+"]
SEXOS = ["M", "F"]
RACAS = ["Branca", "Parda", "Preta", "Amarela", "Indígena", "Ignorado"]
SOROTIPOS = ["DENV-1", "DENV-2", "DENV-3", "DENV-4", "Não informado"]

# ---------------------------------------------------------------------------
# 2. População por município/ano (simula série do IBGE, com crescimento leve)
# ---------------------------------------------------------------------------
# Estimativas populacionais aproximadas (IBGE, base 2024/2025) - usadas apenas
# para dar escala realista ao dado sintético, não são o valor oficial exato.
pop_base = {
    "3200201": 30700,    # Alegre
    "3201209": 198000,   # Cachoeiro de Itapemirim
    "3201506": 126000,   # Colatina
    "3201902": 37000,    # Domingos Martins
    "3202405": 130000,   # Guarapari
    "3203205": 180000,   # Linhares
    "3204906": 134000,   # São Mateus
    "3205002": 520000,   # Serra
    "3205200": 507000,   # Vila Velha
    "3205309": 365000,   # Vitória
}

pop_rows = []
for ano in range(2015, 2025):
    for m in MUNICIPIOS_ES:
        cod = m["cod_municipio"]
        crescimento = (ano - 2015) * 0.008  # ~0.8% ao ano
        pop = int(pop_base[cod] * (1 + crescimento) * np.random.uniform(0.995, 1.01))
        pop_rows.append({"cod_municipio": cod, "ano": ano, "populacao": pop})

df_populacao = pd.DataFrame(pop_rows)
df_populacao.to_csv(f"{BRONZE}/ibge_populacao_municipio_ano.csv", index=False)

# ---------------------------------------------------------------------------
# 3. Notificações de dengue (simula export bruto do SINAN, ano a ano)
#    - Sazonalidade: pico jan-mai (verão/chuvas), poucos casos jun-nov
#    - Anos de epidemia (2016, 2019, 2022, 2024) com volume maior, como ocorre na realidade
# ---------------------------------------------------------------------------
ANOS_EPIDEMIA = {2016: 3.2, 2019: 2.6, 2022: 2.1, 2024: 3.6}

rows = []
notif_id = 1
for ano in range(2015, 2025):
    fator_epidemia = ANOS_EPIDEMIA.get(ano, 1.0)
    for m in MUNICIPIOS_ES:
        cod = m["cod_municipio"]
        pop_ano = df_populacao.query("cod_municipio == @cod and ano == @ano")["populacao"].iloc[0]
        casos_esperados_ano = max(5, int(pop_ano / 1000 * fator_epidemia * np.random.uniform(0.6, 1.4)))

        for _ in range(casos_esperados_ano):
            # sazonalidade: mais peso pros meses 1-5
            mes = np.random.choice(
                range(1, 13),
                p=np.array([0.16, 0.18, 0.17, 0.13, 0.09, 0.05, 0.03, 0.03, 0.03, 0.04, 0.04, 0.05]),
            )
            dia = np.random.randint(1, 28)
            data_notificacao = pd.Timestamp(year=int(ano), month=int(mes), day=int(dia))

            classificacao_final = np.random.choice(
                ["Confirmado", "Descartado", "Confirmado", "Confirmado"], p=[0.55, 0.25, 0.15, 0.05]
            )
            gravidade = np.random.choice(
                ["Dengue leve", "Dengue com sinais de alarme", "Dengue grave"], p=[0.88, 0.10, 0.02]
            )
            evolucao = np.random.choice(
                ["Cura", "Óbito pelo agravo", "Ignorado"], p=[0.965, 0.01, 0.025]
            )
            internacao = "Sim" if (gravidade != "Dengue leve" and np.random.random() < 0.55) else "Não"

            rows.append({
                "notif_id": notif_id,
                "data_notificacao": data_notificacao.strftime("%Y-%m-%d"),
                "cod_municipio": cod,
                "faixa_etaria": np.random.choice(FAIXAS_ETARIAS, p=[0.10,0.12,0.20,0.18,0.15,0.12,0.08,0.05]),
                "sexo": np.random.choice(SEXOS, p=[0.44, 0.56]),
                "raca_cor": np.random.choice(RACAS, p=[0.35,0.45,0.08,0.02,0.02,0.08]),
                "classificacao_final": classificacao_final,
                "gravidade": gravidade,
                "criterio_confirmacao": np.random.choice(["Laboratorial", "Clínico-epidemiológico"], p=[0.4,0.6]),
                "evolucao_caso": evolucao,
                "internacao": internacao,
                "sorotipo": np.random.choice(SOROTIPOS, p=[0.30,0.25,0.15,0.05,0.25]),
            })
            notif_id += 1

df_sinan = pd.DataFrame(rows)
df_sinan.to_csv(f"{BRONZE}/sinan_dengue_raw.csv", index=False)

# dimensão de municípios também vai pro bronze (referência)
pd.DataFrame(MUNICIPIOS_ES).to_csv(f"{BRONZE}/municipios_es.csv", index=False)

print(f"Gerado: {len(df_sinan):,} notificações sintéticas de dengue (2015-2024)")
print(f"Gerado: {len(df_populacao):,} registros de população IBGE (município x ano)")
print(df_sinan.head())
