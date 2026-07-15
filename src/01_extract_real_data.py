"""
01_extract_real_data.py
--------------------------------
Extração REAL dos dados (rodar em ambiente com acesso à internet
DATASUS/IBGE, ex: sua VM/Cloud Run no GCP).

Requisitos:
    pip install pysus pandas requests

Fontes:
    - SINAN Dengue (DATASUS) via PySUS -> arquivos .dbc convertidos automaticamente
    - População por município/ano (IBGE, API SIDRA - tabela 6579)

Saída: CSVs na camada RAW/Bronze, no mesmo layout usado pelo
00_generate_sample_raw.py (para o restante do pipeline funcionar sem alteração).

Nota sobre a API do PySUS: a lib já mudou de assinatura várias vezes.
Confirmamos a versão realmente publicada no PyPI (pysus 0.11.0, a mais
recente - "2.7.0" nunca existiu) inspecionando o código-fonte do pacote
diretamente. A API atual é baseada em classes de banco em
`pysus.ftp.databases.<nome>`: `SINAN().load()` carrega o catálogo de
arquivos do FTP do DATASUS, `get_files(dis_code=..., year=...)` filtra por
doença/ano, e `download(files)` baixa e retorna objeto(s) com método
`.to_dataframe()`.

Importante: o SINAN NÃO tem filtro de UF/estado na consulta - os arquivos
`.dbc` são nacionais (um por doença/ano, ex: `DENGBR20.dbc` = Brasil
inteiro em 2020). Não existe combinação de parâmetros que baixe só um
estado direto do FTP. Por isso baixamos o(s) ano(s) pedido(s) (Brasil) e
filtramos por UF localmente, depois de carregar em DataFrame, usando os
2 primeiros dígitos do código IBGE do município (padrão sem dígito
verificador usado pelo SINAN).
"""

import os
import time
import pandas as pd
import requests

BRONZE = os.environ.get("BRONZE_DIR", "data/bronze")
os.makedirs(BRONZE, exist_ok=True)

# 2 primeiros dígitos do código IBGE de município = código da UF
CODIGO_UF = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16",
    "TO": "17", "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25",
    "PE": "26", "AL": "27", "SE": "28", "BA": "29", "MG": "31", "ES": "32",
    "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43", "MS": "50",
    "MT": "51", "GO": "52", "DF": "53",
}

# candidatos de nome de coluna para o município, na ordem de preferência -
# usados para padronizar o schema de saída em `padronizar_sinan`.
# Prioriza residência (ID_MN_RESI) para ficar consistente com o filtro de
# UF por SG_UF (residência): usar ID_MUNICIP (município de notificação)
# aqui misturaria casos de pacientes de outros estados que só foram
# notificados/atendidos em unidades de saúde do ES.
COLUNAS_MUNICIPIO = ["ID_MN_RESI", "MUN_RESI", "ID_MUNICIP"]

# colunas de sigla da UF já vêm prontas no SINAN - SG_UF é a UF de
# residência do paciente, SG_UF_NOT é a UF onde ocorreu a notificação
# (podem divergir, ex: paciente atendido em outro estado). Preferimos
# residência, que é o recorte padrão em vigilância epidemiológica.
COLUNAS_UF = ["SG_UF", "SG_UF_NOT"]

# todas as colunas brutas do SINAN realmente usadas em algum ponto do
# pipeline (filtro de UF + campos mapeados em padronizar_sinan). Usada pra
# projetar só o necessário na leitura do parquet - ver `_ler_parquet_ano`.
COLUNAS_SINAN_NECESSARIAS = [
    "NU_NOTIFIC", "DT_NOTIFIC", "NU_IDADE_N", "CS_SEXO", "CS_RACA",
    "CLASSI_FIN", "CRITERIO", "EVOLUCAO", "HOSPITALIZ", "SOROTIPO", "SOROTIPO_DENV",
    *COLUNAS_MUNICIPIO, *COLUNAS_UF,
]


def _achar_coluna(df: pd.DataFrame, nomes_possiveis: list[str]) -> str | None:
    for nome in nomes_possiveis:
        for col in df.columns:
            if col.upper() == nome.upper():
                return col
    return None


def _codigo_str(serie: pd.Series) -> pd.Series:
    """
    Normaliza uma coluna de código para string limpa, comparável às chaves
    dos dicionários de tradução (mapa_classificacao, mapa_internacao etc).
    Algumas colunas do SINAN vêm como float64 quando têm valores nulos (ex:
    HOSPITALIZ -> 1.0/2.0/9.0/NaN), o que faz `.astype(str)` gerar "1.0" em
    vez de "1" e quebrar silenciosamente o `.map()` do dicionário.
    """
    return serie.astype(str).str.replace(r"\.0$", "", regex=True)


def _decodificar_faixa_etaria(serie: pd.Series) -> pd.Series:
    """
    Decodifica NU_IDADE_N do SINAN em faixas etárias legíveis. O formato
    oficial é 1 dígito de unidade (1=hora, 2=dia, 3=mês, 4=ano) + 3 dígitos
    de quantidade - ex: "4025" = 25 anos, "3006" = 6 meses (< 1 ano).
    """
    def bucket(codigo: str) -> str | None:
        if not codigo or not codigo.isdigit() or len(codigo) < 4:
            return None
        unidade, quantidade = codigo[0], int(codigo[1:])
        idade_anos = quantidade if unidade == "4" else 0
        if idade_anos < 10:
            return "0-9"
        if idade_anos < 20:
            return "10-19"
        if idade_anos < 30:
            return "20-29"
        if idade_anos < 40:
            return "30-39"
        if idade_anos < 50:
            return "40-49"
        if idade_anos < 60:
            return "50-59"
        if idade_anos < 70:
            return "60-69"
        return "70+"

    return _codigo_str(serie).map(bucket)


# ---------------------------------------------------------------------------
# 1) SINAN - Dengue via PySUS (API de catálogo FTP, filtro de UF local)
# ---------------------------------------------------------------------------
def _ler_parquet_ano(dado, colunas: list[str]) -> pd.DataFrame:
    """
    Equivalente a `Data.to_dataframe()` do PySUS, mas projetando só as
    colunas necessárias (`columns=` do fastparquet) em vez das ~121
    colunas originais do SINAN.

    Anos de epidemia grande (ex: 2024) têm arquivo nacional grande o
    suficiente pra estourar a memória disponível SÓ NA LEITURA - antes
    mesmo de chegar no filtro de UF, que já processamos ano a ano (ver
    `extrair_sinan_dengue`). Reduzir de ~121 para ~15 colunas na leitura
    é o que faz esses anos caberem na memória de ambientes mais modestos
    (ex: Docker Desktop com poucos GB livres).
    """
    import pyarrow.parquet as pq
    from pathlib import Path
    from pysus.data import parse_dftypes

    diretorio = Path(dado.path)
    arquivos_parquet = sorted(diretorio.glob("*.parquet"))
    if not arquivos_parquet:
        return pd.DataFrame()

    partes = []
    for arquivo_parquet in arquivos_parquet:
        colunas_disponiveis = set(pq.ParquetFile(str(arquivo_parquet)).schema.names)
        projetar = [c for c in colunas if c in colunas_disponiveis]
        partes.append(pd.read_parquet(str(arquivo_parquet), engine="fastparquet", columns=projetar))

    return parse_dftypes(pd.concat(partes, ignore_index=True))


def _filtrar_uf(df: pd.DataFrame, uf: str, codigo_uf: str) -> pd.DataFrame:
    col_uf = _achar_coluna(df, COLUNAS_UF)
    if col_uf is not None:
        # SG_UF/SG_UF_NOT no SINAN vêm como código numérico da UF (tabela
        # auxiliar do IBGE, ex: "32" = ES, "35" = SP), não como sigla -
        # conferido inspecionando os valores reais retornados pelo PySUS.
        valores_uf = df[col_uf].astype(str).str.strip()
        return df[valores_uf == codigo_uf]

    # fallback: sem coluna de sigla, deriva a UF pelos 2 primeiros dígitos
    # do código IBGE do município (menos confiável - depende do código já
    # vir sem formatação estranha)
    col_municipio = _achar_coluna(df, COLUNAS_MUNICIPIO)
    if col_municipio is None:
        print(f"Aviso: nenhuma coluna de UF ({COLUNAS_UF}) nem de município "
              f"({COLUNAS_MUNICIPIO}) encontrada; não foi possível filtrar por "
              f"UF={uf}. Mantendo os dados nacionais sem filtro (uso de memória "
              f"bem mais alto).")
        return df

    return df[df[col_municipio].astype(str).str.zfill(7).str[:2] == codigo_uf]


def extrair_sinan_dengue(anos: list[int], uf: str = "ES") -> pd.DataFrame:
    """
    Baixa as notificações de dengue do SINAN e filtra localmente pelo estado
    `uf`, usando o código do município.

    Baixa e filtra UM ANO DE CADA VEZ: cada arquivo é nacional (pode ter
    milhões de linhas em anos de epidemia, ex: 2024) e concatenar todos os
    anos ANTES de filtrar por UF estoura a memória disponível em ambientes
    com poucos GB de RAM livre (ex: Docker Desktop no Windows, cujo limite
    de memória da VM costuma ser bem menor do que o configurado em
    `deploy.resources.limits` do docker-compose.yml - esse limite só vale
    dentro do que a VM realmente tem alocado). Filtrando logo após cada ano,
    só mantemos em memória o subconjunto (bem menor) do estado de interesse.
    """
    from pysus.ftp.databases.sinan import SINAN

    codigo_uf = CODIGO_UF.get(uf.upper())
    if codigo_uf is None:
        raise ValueError(f"UF desconhecida: {uf!r}. Use a sigla (ex: 'ES', 'SP').")

    print(f"Consultando catálogo do SINAN (DATASUS FTP) para DENG, anos={anos}...")
    db = SINAN().load()
    arquivos = db.get_files(dis_code="DENG", year=anos)

    if not arquivos:
        print(f"Aviso: nenhum arquivo encontrado no SINAN para DENG nos anos {anos}. "
              f"Confira se os anos pedidos realmente têm dados publicados.")
        return pd.DataFrame()

    print(f"Arquivos encontrados ({len(arquivos)}): {[str(f) for f in arquivos]}")

    partes_filtradas = []
    for arquivo in arquivos:
        print(f"Baixando e convertendo {arquivo} (Brasil inteiro)...")
        dado = db.download(arquivo)
        df_ano = _ler_parquet_ano(dado, COLUNAS_SINAN_NECESSARIAS)

        if df_ano.empty:
            print(f"  {arquivo}: nenhum registro retornado.")
            continue

        df_ano = _filtrar_uf(df_ano, uf, codigo_uf)
        print(f"  {arquivo}: {len(df_ano):,} registros de UF={uf}")
        if not df_ano.empty:
            partes_filtradas.append(df_ano)
        del dado

    if not partes_filtradas:
        print(f"Aviso: nenhum registro restou para UF={uf} nos anos {anos} - "
              f"pode ser normal se o estado realmente não teve notificações nesses anos.")
        return pd.DataFrame()

    df = pd.concat(partes_filtradas, ignore_index=True)
    print(f"Total de registros de UF={uf} somando todos os anos: {len(df):,}")
    return df


def padronizar_sinan(df_raw: pd.DataFrame) -> pd.DataFrame:
    """
    Mapeia as colunas do layout oficial do SINAN (dicionário de dados do
    Ministério da Saúde) para o schema simplificado usado no restante do
    pipeline. Os nomes de coluna abaixo seguem o dicionário de dados oficial
    da Notificação Individual + investigação de Dengue; confira a versão
    vigente no Guia de Vigilância em Saúde antes de rodar em produção, pois
    o layout já mudou de versão algumas vezes - e a lib PySUS também pode
    renomear/normalizar colunas dependendo da versão instalada.
    """
    colunas_saida = [
        "notif_id", "data_notificacao", "cod_municipio", "faixa_etaria", "sexo",
        "raca_cor", "classificacao_final", "gravidade", "criterio_confirmacao",
        "evolucao_caso", "internacao", "sorotipo",
    ]

    if df_raw is None or df_raw.empty:
        return pd.DataFrame(columns=colunas_saida)

    mapa_classificacao = {
        "5": "Descartado", "10": "Confirmado", "11": "Confirmado", "12": "Confirmado",
    }
    # CLASSI_FIN também carrega a gravidade dos casos confirmados de dengue (10/11/12)
    mapa_gravidade = {
        "10": "Dengue leve", "11": "Dengue com sinais de alarme", "12": "Dengue grave",
    }
    mapa_criterio = {"1": "Laboratorial", "2": "Clínico-epidemiológico", "3": "Em investigação"}
    mapa_evolucao = {"1": "Cura", "2": "Óbito pelo agravo", "3": "Óbito por outra causa", "9": "Ignorado"}
    mapa_sexo = {"M": "M", "F": "F", "I": "Ignorado"}
    mapa_internacao = {"1": "Sim", "2": "Não", "9": "Ignorado"}

    # nomes de coluna candidatos por campo (cobre variações mais comuns entre layouts/versões)
    candidatos = {
        "notif_id": ["NU_NOTIFIC"],
        "data_notificacao": ["DT_NOTIFIC"],
        "cod_municipio": COLUNAS_MUNICIPIO,
        "faixa_etaria": ["NU_IDADE_N"],
        "sexo": ["CS_SEXO"],
        "raca_cor": ["CS_RACA"],
        "classificacao_final": ["CLASSI_FIN"],
        "criterio_confirmacao": ["CRITERIO"],
        "evolucao_caso": ["EVOLUCAO"],
        "internacao": ["HOSPITALIZ"],
        "sorotipo": ["SOROTIPO", "SOROTIPO_DENV"],
    }

    colunas_encontradas = {}
    colunas_faltando = []
    for campo, nomes in candidatos.items():
        col = _achar_coluna(df_raw, nomes)
        colunas_encontradas[campo] = col
        if col is None:
            colunas_faltando.append((campo, nomes))

    if colunas_faltando:
        print("AVISO: as seguintes colunas esperadas não foram encontradas no retorno do PySUS:")
        for campo, nomes in colunas_faltando:
            print(f"  - {campo}: procurei por {nomes}")
        print("Confira `df_raw.columns` manualmente e ajuste o dicionário `candidatos` acima "
              "em padronizar_sinan() com o nome correto.")

    if colunas_encontradas["notif_id"] is not None:
        notif_id = df_raw[colunas_encontradas["notif_id"]]
    else:
        # NU_NOTIFIC não vem nos exports públicos do SINAN via PySUS (ao
        # menos para DENG) - sem ela, deixar a coluna nula faria o dedup/
        # dropna de 02_bronze_to_silver.py descartar TODAS as linhas. Como
        # não há outro identificador único natural nesses dados, geramos um
        # ID sequencial (não deduplica de verdade, mas também não descarta
        # linhas válidas por engano).
        print("Aviso: sem coluna de ID de notificação (NU_NOTIFIC); gerando "
              "notif_id sequencial - a deduplicação por notif_id vira um no-op.")
        notif_id = pd.RangeIndex(len(df_raw))

    df = pd.DataFrame({
        "notif_id": notif_id,
        "data_notificacao": pd.to_datetime(df_raw[colunas_encontradas["data_notificacao"]], errors="coerce") if colunas_encontradas["data_notificacao"] else None,
        "cod_municipio": df_raw[colunas_encontradas["cod_municipio"]] if colunas_encontradas["cod_municipio"] else None,
        "faixa_etaria": _decodificar_faixa_etaria(df_raw[colunas_encontradas["faixa_etaria"]]) if colunas_encontradas["faixa_etaria"] else None,
        "sexo": df_raw[colunas_encontradas["sexo"]].map(mapa_sexo) if colunas_encontradas["sexo"] else None,
        "raca_cor": df_raw[colunas_encontradas["raca_cor"]] if colunas_encontradas["raca_cor"] else None,
        "classificacao_final": _codigo_str(df_raw[colunas_encontradas["classificacao_final"]]).map(mapa_classificacao) if colunas_encontradas["classificacao_final"] else None,
        "gravidade": _codigo_str(df_raw[colunas_encontradas["classificacao_final"]]).map(mapa_gravidade) if colunas_encontradas["classificacao_final"] else None,
        "criterio_confirmacao": _codigo_str(df_raw[colunas_encontradas["criterio_confirmacao"]]).map(mapa_criterio) if colunas_encontradas["criterio_confirmacao"] else None,
        "evolucao_caso": _codigo_str(df_raw[colunas_encontradas["evolucao_caso"]]).map(mapa_evolucao) if colunas_encontradas["evolucao_caso"] else None,
        "internacao": _codigo_str(df_raw[colunas_encontradas["internacao"]]).map(mapa_internacao) if colunas_encontradas["internacao"] else None,
        "sorotipo": df_raw[colunas_encontradas["sorotipo"]] if colunas_encontradas["sorotipo"] else None,
    })
    return df


# região de saúde (SESA-ES) já conferida manualmente para estes 10
# municípios; os demais municípios do ES entram como "Não informado" -
# não temos uma fonte oficial confiável pra macrorregião de saúde completa
# de todos os 78 municípios do estado.
REGIAO_SAUDE_CONHECIDA = {
    "3200201": "Sul", "3201209": "Sul", "3201506": "Noroeste",
    "3201902": "Central Serrana", "3202405": "Metropolitana",
    "3203205": "Norte", "3204906": "Norte", "3205002": "Metropolitana",
    "3205200": "Metropolitana", "3205309": "Metropolitana",
}


def montar_dimensao_municipios_es(tentativas: int = 3) -> pd.DataFrame:
    """
    Busca a lista oficial dos 78 municípios do ES na API de localidades do
    IBGE (não precisa de autenticação, é a mesma base do Censo/SIDRA).
    Doc: https://servicodados.ibge.gov.br/api/docs/localidades
    """
    url = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/32/municipios"
    for tentativa in range(1, tentativas + 1):
        try:
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            break
        except requests.exceptions.RequestException as e:
            if tentativa == tentativas:
                raise
            espera = 2 ** tentativa
            print(f"Aviso: falha ao consultar lista de municípios do IBGE (tentativa "
                  f"{tentativa}/{tentativas}): {e}. Tentando de novo em {espera}s...")
            time.sleep(espera)

    municipios = resp.json()
    linhas = [
        {
            "cod_municipio": str(m["id"]),
            "nome_municipio": m["nome"],
            "regiao_saude": REGIAO_SAUDE_CONHECIDA.get(str(m["id"]), "Não informado"),
        }
        for m in municipios
    ]
    return pd.DataFrame(linhas)


# ---------------------------------------------------------------------------
# 2) IBGE - População por município/ano via API SIDRA
# ---------------------------------------------------------------------------
def extrair_populacao_ibge(cod_municipios: list[str], anos: list[int], tentativas: int = 3) -> pd.DataFrame:
    """
    Usa a API do SIDRA/IBGE (tabela 6579 - Estimativas de população).
    Doc: https://sidra.ibge.gov.br/tabela/6579

    Faz algumas tentativas com backoff antes de desistir - a API do SIDRA
    já se mostrou instável (timeouts esporádicos), e sem retry isso derruba
    o pipeline inteiro mesmo depois do SINAN já ter baixado com sucesso.
    """
    linhas = []
    for ano in anos:
        municipios_str = ",".join(cod_municipios)
        url = (
            f"https://apisidra.ibge.gov.br/values/t/6579/n6/{municipios_str}"
            f"/v/9324/p/{ano}"
        )
        for tentativa in range(1, tentativas + 1):
            try:
                resp = requests.get(url, timeout=30)
                resp.raise_for_status()
                break
            except requests.exceptions.RequestException as e:
                if tentativa == tentativas:
                    raise
                espera = 2 ** tentativa
                print(f"Aviso: falha ao consultar IBGE para {ano} (tentativa {tentativa}/{tentativas}): {e}. "
                      f"Tentando de novo em {espera}s...")
                time.sleep(espera)

        dados = resp.json()[1:]  # primeira linha é cabeçalho
        for d in dados:
            linhas.append({
                "cod_municipio": d["D1C"],
                "ano": ano,
                "populacao": int(d["V"]),
            })
    return pd.DataFrame(linhas)


if __name__ == "__main__":
    ano_inicio = int(os.environ.get("ANO_INICIO", 2015))
    ano_fim = int(os.environ.get("ANO_FIM", 2024))
    ANOS = list(range(ano_inicio, ano_fim + 1))

    print(f"Extraindo dados de {ano_inicio} a {ano_fim} ({len(ANOS)} anos)...")

    print("Buscando lista oficial dos 78 municípios do ES (API de localidades do IBGE)...")
    df_municipios = montar_dimensao_municipios_es()
    df_municipios.to_csv(f"{BRONZE}/municipios_es.csv", index=False)
    print(f"Dimensão de municípios: {len(df_municipios)} municípios do ES.")

    df_sinan_raw = extrair_sinan_dengue(anos=ANOS, uf="ES")
    df_sinan = padronizar_sinan(df_sinan_raw)
    df_sinan.to_csv(f"{BRONZE}/sinan_dengue_raw.csv", index=False)

    df_pop = extrair_populacao_ibge(df_municipios["cod_municipio"].tolist(), ANOS)
    df_pop.to_csv(f"{BRONZE}/ibge_populacao_municipio_ano.csv", index=False)

    print("Extração real concluída.")
