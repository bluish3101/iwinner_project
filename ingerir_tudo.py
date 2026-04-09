import logging
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

from core.knowledge.knowledge_ingestion import KnowledgeIngestion
from core.knowledge.pdf_processor import RAW_PDF_DIR

ingestion = KnowledgeIngestion()
pdfs = ingestion.get_raw_pdfs()

print(f"\n{'='*50}")
print(f"PDFs encontrados: {len(pdfs)}")
print(f"{'='*50}\n")

ok, falhas = 0, []

for i, pdf in enumerate(pdfs, 1):
    print(f"\n[{i}/{len(pdfs)}] Processando: {pdf.name}")
    try:
        result = ingestion.ingest(pdf)
        if result["success"]:
            print(f"  ✅ {result['action'].upper()} | {result.get('point_count', 0)} chunks")
            ok += 1
        else:
            print(f"  ❌ FALHA: {result['message']}")
            falhas.append(pdf.name)
    except Exception as e:
        print(f"  ❌ ERRO: {e}")
        falhas.append(pdf.name)

print(f"\n{'='*50}")
print(f"✅ Sucesso: {ok}/{len(pdfs)}")
if falhas:
    print(f"❌ Falhas ({len(falhas)}):")
    for f in falhas:
        print(f"   - {f}")
print(f"{'='*50}\n")
