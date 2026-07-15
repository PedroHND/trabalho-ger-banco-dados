"""
02_bronze_to_silver.py
--------------------------------
Camada Silver: limpeza, padronização e enriquecimento dos dados brutos.

Regras aplicadas:
    - Remove notificações com data inválida ou município nulo
    - Remove duplicidade por notif_id
    - Padroniza texto (trim, capitalização)
    - Cria colunas derivadas de tempo (ano, mes, semana epidemiológica, estação)
    - Faz join com a dimensão de municípios (nome, região de saúde)
"""

import os
import pandas as pd

BRONZE = os.environ.get("BRONZE_DIR", "data/bronze")
SILVER = os.environ.get("SILVER_DIR", "data/silver")
os.makedirs(SILVER, exist_ok=True)


def estacao_do_ano(mes: int) -> str:
    if mes in (12, 1, 2):
        return "Verão"
    if mes in (3, 4, 5):
        return "Outono"
    if mes in (6, 7, 8):
        return "Inverno"
    return "Primavera"


def main():
    df = pd.read_csv(f"{BRONZE}/sinan_dengue_raw.csv")
    df_municipios = pd.read_csv(f"{BRONZE}/municipios_es.csv", dtype={"cod_municipio": str}).drop_duplicates("cod_municipio")
    df_pop = pd.read_csv(f"{BRONZE}/ibge_populacao_municipio_ano.csv")

    # normaliza para o código IBGE de 6 dígitos (sem dígito verificador),
    # que é o formato nativo do SINAN - a extração real usa código de 7
    # dígitos vindo do IBGE (município + regiões/população), então sem essa
    # normalização o merge com df_municipios/df_pop não bate nenhuma linha
    # no modo MODE=real (no modo sample os dois lados já vêm com 7 dígitos,
    # e truncar os dois igualmente não muda o resultado)
    df["cod_municipio"] = df["cod_municipio"].astype(str).str[:6]
    df_municipios["cod_municipio"] = df_municipios["cod_municipio"].astype(str).str[:6]
    df_pop["cod_municipio"] = df_pop["cod_municipio"].astype(str).str[:6]

    n_inicial = len(df)

    # --- limpeza básica -----------------------------------------------------
    df["data_notificacao"] = pd.to_datetime(df["data_notificacao"], errors="coerce")
    df = df.dropna(subset=["data_notificacao", "cod_municipio", "notif_id"])
    df = df.drop_duplicates(subset=["notif_id"])

    for col in ["sexo", "raca_cor", "classificacao_final", "gravidade",
                "criterio_confirmacao", "evolucao_caso", "internacao", "sorotipo", "faixa_etaria"]:
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip()

    # remove registros descartados (não são casos de dengue) para as métricas de caso,
    # mas mantém uma cópia completa (silver "full") para quem quiser analisar descartes também
    df.to_csv(f"{SILVER}/sinan_dengue_full.csv", index=False)
    df_casos = df[df["classificacao_final"] == "Confirmado"].copy()

    # --- colunas derivadas de tempo ------------------------------------------
    df_casos["ano"] = df_casos["data_notificacao"].dt.year
    df_casos["mes"] = df_casos["data_notificacao"].dt.month
    df_casos["semana_epidemiologica"] = df_casos["data_notificacao"].dt.isocalendar().week
    df_casos["estacao"] = df_casos["mes"].apply(estacao_do_ano)

    # --- enriquecimento com dimensão de município -----------------------------
    df_casos = df_casos.merge(df_municipios, on="cod_municipio", how="left")

    df_casos.to_csv(f"{SILVER}/dengue_casos_confirmados.csv", index=False)
    df_pop.to_csv(f"{SILVER}/populacao_municipio_ano.csv", index=False)

    print(f"Bronze: {n_inicial:,} registros brutos")
    print(f"Silver (full, deduplicado): {len(df):,} registros")
    print(f"Silver (casos confirmados): {len(df_casos):,} registros")
    print(f"Removidos/descartados: {n_inicial - len(df):,} (inválidos/duplicados)")


if __name__ == "__main__":
    main()
