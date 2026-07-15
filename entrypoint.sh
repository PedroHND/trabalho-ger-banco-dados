#!/bin/bash
set -e

# MODE=sample  -> gera dados sintéticos (padrão, não precisa de internet)
# MODE=real    -> extrai dados reais do DATASUS/IBGE (precisa de internet liberada)
MODE=${MODE:-sample}

echo "============================================================"
echo " Data Mart Dengue - modo: $MODE"
echo "============================================================"

if [ "$MODE" = "real" ]; then
    echo ">> Extraindo dados REAIS (SINAN via PySUS + IBGE via SIDRA)..."
    python src/01_extract_real_data.py
else
    echo ">> Gerando dados SINTÉTICOS para teste do pipeline..."
    python src/00_generate_sample_raw.py
fi

echo ""
echo ">> Rodando pipeline Bronze -> Silver -> Gold..."
python src/run_pipeline.py

echo ""
echo "Pipeline concluído. Resultado em /app/data/gold (montado no host via volume)."

# Permite rodar outro comando no lugar (ex: docker run ... bash)
exec "$@"
