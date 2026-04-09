from qdrant_client import QdrantClient 
from collections import Counter 
client = QdrantClient(host='127.0.0.1', port=6333) 
results, _ = client.scroll('knowledge_base', limit=100, with_payload=True) 
sources = Counter(p.payload.get('source_file', 'N/A') for p in results) 
print(f'Amostras de source_file ({len(sources)} distintas):') 
[print(f'  {c:3d}x  {s}') for s, c in sorted(sources.items())] 
