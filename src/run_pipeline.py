"""
run_pipeline.py
--------------------------------
Orquestra o pipeline completo: Bronze -> Silver -> Gold.

Uso:
    # Com dados de teste (sintéticos, para validar o pipeline):
    python src/00_generate_sample_raw.py
    python src/run_pipeline.py

    # Com dados reais (ambiente com internet DATASUS/IBGE):
    python src/01_extract_real_data.py
    python src/run_pipeline.py
"""

import subprocess
import sys

PASSOS = [
    ("Bronze -> Silver", "src/02_bronze_to_silver.py"),
    ("Silver -> Gold", "src/03_silver_to_gold.py"),
]


def main():
    for nome, script in PASSOS:
        print(f"\n{'='*60}\n>> Executando: {nome} ({script})\n{'='*60}")
        resultado = subprocess.run([sys.executable, script])
        if resultado.returncode != 0:
            print(f"Falha na etapa '{nome}'. Abortando pipeline.")
            sys.exit(1)
    print("\nPipeline concluído com sucesso. Tabelas Gold disponíveis em data/gold/")


if __name__ == "__main__":
    main()
