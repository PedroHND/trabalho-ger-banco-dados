"""
03_silver_to_gold.py
--------------------------------
Camada Gold: monta o Data Mart em esquema estrela.

Saída (data/gold/):
    dim_tempo.csv
    dim_local.csv
    dim_paciente.csv
    dim_classificacao.csv
    fato_dengue.csv   (grão: 1 linha = 1 combinação tempo x local x paciente x classificação,
                        com medidas agregadas + taxa de incidência)
"""

import os
import pandas as pd

SILVER = os.environ.get("SILVER_DIR", "data/silver")
GOLD = os.environ.get("GOLD_DIR", "data/gold")
os.makedirs(GOLD, exist_ok=True)


def build_dim_tempo(df: pd.DataFrame) -> pd.DataFrame:
    dim = df[["data_notificacao", "ano", "mes", "semana_epidemiologica", "estacao"]].drop_duplicates()
    dim = dim.sort_values("data_notificacao").reset_index(drop=True)
    dim.insert(0, "sk_tempo", range(1, len(dim) + 1))
    return dim


def build_dim_local(df: pd.DataFrame) -> pd.DataFrame:
    dim = df[["cod_municipio", "nome_municipio", "regiao_saude"]].drop_duplicates().reset_index(drop=True)
    dim.insert(0, "sk_local", range(1, len(dim) + 1))
    return dim


def build_dim_paciente(df: pd.DataFrame) -> pd.DataFrame:
    dim = df[["faixa_etaria", "sexo", "raca_cor"]].drop_duplicates().reset_index(drop=True)
    dim.insert(0, "sk_paciente", range(1, len(dim) + 1))
    return dim


def build_dim_classificacao(df: pd.DataFrame) -> pd.DataFrame:
    dim = df[["gravidade", "criterio_confirmacao", "evolucao_caso", "sorotipo", "internacao"]].drop_duplicates().reset_index(drop=True)
    dim.insert(0, "sk_classificacao", range(1, len(dim) + 1))
    return dim


def main():
    df = pd.read_csv(f"{SILVER}/dengue_casos_confirmados.csv", dtype={"cod_municipio": str})
    df["data_notificacao"] = pd.to_datetime(df["data_notificacao"])
    df_pop = pd.read_csv(f"{SILVER}/populacao_municipio_ano.csv", dtype={"cod_municipio": str})

    # --- dimensões -----------------------------------------------------------
    dim_tempo = build_dim_tempo(df)
    dim_local = build_dim_local(df)
    dim_paciente = build_dim_paciente(df)
    dim_classificacao = build_dim_classificacao(df)

    # --- resolve as chaves substitutas (surrogate keys) na fato ---------------
    fato = df.merge(dim_tempo, on=["data_notificacao", "ano", "mes", "semana_epidemiologica", "estacao"], how="left")
    fato = fato.merge(dim_local, on=["cod_municipio", "nome_municipio", "regiao_saude"], how="left")
    fato = fato.merge(dim_paciente, on=["faixa_etaria", "sexo", "raca_cor"], how="left")
    fato = fato.merge(
        dim_classificacao,
        on=["gravidade", "criterio_confirmacao", "evolucao_caso", "sorotipo", "internacao"],
        how="left",
    )

    # --- agrega medidas no grão desejado (dia x município x perfil paciente x classificação) ---
    fato_agregada = (
        fato.groupby(["sk_tempo", "sk_local", "sk_paciente", "sk_classificacao"])
        .agg(
            qtd_casos=("notif_id", "count"),
            qtd_obitos=("evolucao_caso", lambda s: (s == "Óbito pelo agravo").sum()),
            qtd_internacoes=("internacao", lambda s: (s == "Sim").sum()),
        )
        .reset_index()
    )

    # --- calcula taxa de incidência por 100 mil habitantes ---------------------
    # (usa ano + município, então precisamos trazer de volta essas colunas)
    aux = fato_agregada.merge(dim_tempo[["sk_tempo", "ano"]], on="sk_tempo", how="left")
    aux = aux.merge(dim_local[["sk_local", "cod_municipio"]], on="sk_local", how="left")
    aux = aux.merge(df_pop, on=["cod_municipio", "ano"], how="left")
    fato_agregada["taxa_incidencia_100k"] = (aux["qtd_casos"] / aux["populacao"]) * 100_000

    # --- grava tabelas gold ----------------------------------------------------
    dim_tempo.to_csv(f"{GOLD}/dim_tempo.csv", index=False)
    dim_local.to_csv(f"{GOLD}/dim_local.csv", index=False)
    dim_paciente.to_csv(f"{GOLD}/dim_paciente.csv", index=False)
    dim_classificacao.to_csv(f"{GOLD}/dim_classificacao.csv", index=False)
    fato_agregada.to_csv(f"{GOLD}/fato_dengue.csv", index=False)

    print("Modelo dimensional (Gold) construído com sucesso:")
    print(f"  dim_tempo:          {len(dim_tempo):,} linhas")
    print(f"  dim_local:          {len(dim_local):,} linhas")
    print(f"  dim_paciente:       {len(dim_paciente):,} linhas")
    print(f"  dim_classificacao:  {len(dim_classificacao):,} linhas")
    print(f"  fato_dengue:        {len(fato_agregada):,} linhas")
    print(f"  total de casos representados na fato: {fato_agregada['qtd_casos'].sum():,}")


if __name__ == "__main__":
    main()
