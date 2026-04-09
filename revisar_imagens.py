import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

from core.knowledge.knowledge_ingestion import KnowledgeIngestion
from core.knowledge.pdf_processor import process_pdf

ing = KnowledgeIngestion()
pdfs = ing.get_raw_pdfs()

print(f"PDFs para revisão: {len(pdfs)}")

for i, pdf in enumerate(pdfs, 1):
    print(f"\n[{i}/{len(pdfs)}] Review: {pdf.name}")
    md_path, _ = process_pdf(pdf_path=pdf, openai_api_key="", review_mode=True)
    # md_path será None por design no review_mode
