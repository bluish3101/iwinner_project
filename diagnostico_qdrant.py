# diagnostico_qdrant.py 
import sys, time 
from pathlib import Path 
sys.path.insert(0, str(Path(__file__).resolve().parent)) 
from app.config import QDRANT_HOST, QDRANT_PORT, QDRANT_COLLECTION_NAME 
from loguru import logger 
logger.info("=== DIAGNOSTICO QDRANT ===") 
logger.info(f"Host     : {QDRANT_HOST}:{QDRANT_PORT}") 
logger.info(f"Colecao  : {QDRANT_COLLECTION_NAME}") 
logger.info("Conectando ao servidor Qdrant...") 
t0 = time.perf_counter() 
from qdrant_client import QdrantClient 
client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT) 
t1 = time.perf_counter() 
logger.info(f"Cliente conectado em {t1 - t0:.1f}s") 
cols = client.get_collections() 
logger.info(f"Colecoes encontradas: {len(cols.collections)}") 
[logger.info(f"  - {c.name}") for c in cols.collections] 
try: 
    info = client.get_collection(QDRANT_COLLECTION_NAME) 
    t2 = time.perf_counter() 
    logger.info(f"Colecao obtida em {t2 - t1:.1f}s") 
    logger.info(f"Pontos : {info.points_count}") 
    logger.info(f"Status : {info.status}") 
    logger.info(f"TEMPO TOTAL: {t2 - t0:.1f}s") 
except Exception as e: 
    logger.warning(f"Colecao '{QDRANT_COLLECTION_NAME}' nao encontrada: {e}") 
    logger.info("(Normal se nenhum PDF foi ingerido ainda)") 
