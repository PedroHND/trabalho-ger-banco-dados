"""
app.py — Dashboard web do Data Mart Dengue
--------------------------------------------
Lê as tabelas Gold (fato + dimensões) e serve 5 dashboards interativos
(Plotly) em uma página web via Flask.

Rodar localmente:
    pip install -r requirements.txt
    python app.py
    # abrir http://localhost:5000

Rodar via Docker: veja docker-compose.yml na raiz do projeto.
"""

import os
import pandas as pd
import plotly.express as px
import plotly.io as pio
from flask import Flask, jsonify, render_template, request

GOLD_DIR = os.environ.get("GOLD_DIR", "/app/data/gold")

app = Flask(__name__)

MESES_PT = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
    7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
}


def carregar_dados():
    """Carrega e junta a fato com as dimensões. Retorna None se os arquivos
    ainda não existirem (pipeline não rodou)."""
    caminhos = ["fato_dengue.csv", "dim_tempo.csv", "dim_local.csv",
                "dim_paciente.csv", "dim_classificacao.csv"]
    faltando = [c for c in caminhos if not os.path.exists(os.path.join(GOLD_DIR, c))]
    if faltando:
        return None

    fato = pd.read_csv(os.path.join(GOLD_DIR, "fato_dengue.csv"))
    dim_tempo = pd.read_csv(os.path.join(GOLD_DIR, "dim_tempo.csv"))
    dim_local = pd.read_csv(os.path.join(GOLD_DIR, "dim_local.csv"),
                             dtype={"cod_municipio": str})
    dim_paciente = pd.read_csv(os.path.join(GOLD_DIR, "dim_paciente.csv"))
    dim_classificacao = pd.read_csv(os.path.join(GOLD_DIR, "dim_classificacao.csv"))

    df = (
        fato
        .merge(dim_tempo, on="sk_tempo", how="left")
        .merge(dim_local, on="sk_local", how="left")
        .merge(dim_paciente, on="sk_paciente", how="left")
        .merge(dim_classificacao, on="sk_classificacao", how="left")
    )
    return df


def opcoes_filtro(df):
    """Valores distintos disponíveis para popular os campos de filtro -
    sempre calculados a partir do dado COMPLETO (não do já filtrado), pra
    as opções não sumirem do formulário conforme o usuário filtra."""
    return {
        "anos": sorted(int(a) for a in df["ano"].dropna().unique()),
        "municipios": sorted(df["nome_municipio"].dropna().unique()),
        "sexos": sorted(df["sexo"].dropna().unique()),
        "gravidades": sorted(df["gravidade"].dropna().unique()),
    }


def aplicar_filtros(df, args):
    """Aplica os filtros vindos da query string (GET) - assim a URL fica
    compartilhável/atualizável com o mesmo recorte aplicado."""
    ano_inicio = args.get("ano_inicio", type=int)
    ano_fim = args.get("ano_fim", type=int)
    municipios = args.getlist("municipio")
    sexos = args.getlist("sexo")
    gravidades = args.getlist("gravidade")

    if ano_inicio is not None:
        df = df[df["ano"] >= ano_inicio]
    if ano_fim is not None:
        df = df[df["ano"] <= ano_fim]
    if municipios:
        df = df[df["nome_municipio"].isin(municipios)]
    if sexos:
        df = df[df["sexo"].isin(sexos)]
    if gravidades:
        df = df[df["gravidade"].isin(gravidades)]
    return df


def grafico_serie_historica(df):
    agg = df.groupby(["ano", "mes"], as_index=False)["qtd_casos"].sum()
    agg["periodo"] = agg["ano"].astype(str) + "-" + agg["mes"].astype(str).str.zfill(2)
    agg = agg.sort_values("periodo")
    fig = px.line(agg, x="periodo", y="qtd_casos", markers=True,
                  title="1. Série histórica de casos confirmados (mês a mês)")
    fig.update_layout(xaxis_title="Período", yaxis_title="Casos", xaxis_tickangle=-45)
    return fig


def grafico_incidencia_municipio(df):
    agg = df.groupby(["nome_municipio", "ano"], as_index=False)["taxa_incidencia_100k"].mean()
    fig = px.bar(agg, x="nome_municipio", y="taxa_incidencia_100k", color="ano",
                 barmode="group",
                 title="2. Taxa média de incidência por 100 mil habitantes, por município/ano")
    fig.update_layout(xaxis_title="Município", yaxis_title="Taxa por 100k hab.", xaxis_tickangle=-30,
                       bargap=0.3, bargroupgap=0.1)
    return fig


def grafico_sazonalidade(df):
    agg = df.groupby(["ano", "mes"], as_index=False)["qtd_casos"].sum()
    pivot = agg.pivot(index="ano", columns="mes", values="qtd_casos").fillna(0)
    pivot = pivot.rename(columns=MESES_PT)
    # ano mais recente no topo, mais antigo embaixo (ordem invertida em
    # relação ao índice cronológico ascendente do pivot)
    pivot = pivot.sort_index(ascending=False)
    # eixo Y como categórico (string) em vez de numérico - senão o Plotly
    # escolhe o espaçamento dos ticks automaticamente e pula anos
    pivot.index = pivot.index.astype(int).astype(str)
    fig = px.imshow(pivot, aspect="auto", color_continuous_scale="OrRd",
                     title="3. Sazonalidade — casos por mês x ano (heatmap)")
    fig.update_layout(xaxis_title="Mês", yaxis_title="Ano")
    fig.update_yaxes(type="category")
    return fig


def grafico_perfil_demografico(df):
    agg = df.groupby(["faixa_etaria", "sexo"], as_index=False)["qtd_casos"].sum()
    fig = px.bar(agg, x="faixa_etaria", y="qtd_casos", color="sexo", barmode="group",
                 title="4. Perfil demográfico dos casos (faixa etária x sexo)",
                 category_orders={"faixa_etaria": sorted(df["faixa_etaria"].dropna().unique())})
    fig.update_layout(xaxis_title="Faixa etária", yaxis_title="Casos")
    return fig


def grafico_gravidade_letalidade(df):
    agg = df.groupby("gravidade", as_index=False).agg(
        casos=("qtd_casos", "sum"), obitos=("qtd_obitos", "sum")
    )
    agg["letalidade_pct"] = (agg["obitos"] / agg["casos"] * 100).round(3)
    # escala log no eixo Y: "Dengue leve" tem ordens de grandeza mais casos
    # que "Dengue grave", então em escala linear a menor barra nem aparece
    fig = px.bar(agg, x="gravidade", y="casos", custom_data=["obitos", "letalidade_pct"],
                 title="5. Casos por gravidade (rótulo = óbitos e % de letalidade)",
                 log_y=True)
    fig.update_traces(
        texttemplate="%{y:,} casos<br>%{customdata[0]:,} óbitos (%{customdata[1]}% letalidade)",
        textposition="outside",
    )
    fig.update_layout(xaxis_title="Gravidade", yaxis_title="Casos (escala log)")
    return fig


# registro dos gráficos: nome usado na URL da API -> função geradora.
# cada card do dashboard tem seu próprio filtro independente que chama
# /api/grafico/<nome> via AJAX, sem recarregar os outros painéis
GRAFICOS = {
    "serie_historica": grafico_serie_historica,
    "incidencia_municipio": grafico_incidencia_municipio,
    "sazonalidade": grafico_sazonalidade,
    "perfil_demografico": grafico_perfil_demografico,
    "gravidade_letalidade": grafico_gravidade_letalidade,
}


def _renderizar_grafico_ou_aviso(nome, df):
    df_filtrado = aplicar_filtros(df, request.args)
    if df_filtrado.empty:
        return ('<div class="aviso-sem-resultado">Nenhum caso encontrado para '
                'esse filtro. Tente ampliar o período ou remover algum filtro.</div>')
    fig = GRAFICOS[nome](df_filtrado)
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


@app.route("/api/grafico/<nome>")
def api_grafico(nome):
    """Re-renderiza UM gráfico com o filtro daquele painel específico -
    usado pelo JS de cada card pra atualizar só aquele painel, sem afetar
    os demais."""
    if nome not in GRAFICOS:
        return jsonify(erro=f"gráfico desconhecido: {nome}"), 404

    df = carregar_dados()
    if df is None or df.empty:
        return jsonify(erro="pipeline ainda não gerou dados"), 404

    return _renderizar_grafico_ou_aviso(nome, df)


@app.route("/")
def index():
    df = carregar_dados()
    if df is None or df.empty:
        return render_template("sem_dados.html")

    opcoes = opcoes_filtro(df)

    graficos_html = {
        nome: pio.to_html(func(df), full_html=False, include_plotlyjs=(i == 0))
        for i, (nome, func) in enumerate(GRAFICOS.items())
    }

    kpis = {
        "total_casos": int(df["qtd_casos"].sum()),
        "total_obitos": int(df["qtd_obitos"].sum()),
        "total_internacoes": int(df["qtd_internacoes"].sum()),
        "municipios": df["nome_municipio"].nunique(),
        "periodo": f"{int(df['ano'].min())}–{int(df['ano'].max())}",
    }

    return render_template("index.html", graficos=graficos_html, kpis=kpis, opcoes=opcoes)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
