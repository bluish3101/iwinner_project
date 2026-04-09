set UV_CACHE_DIR=C:\uv_cache




projeto_winner/
├── pyproject.toml
├── .env
├── .env.example
├── .gitignore
├── README.md
├── alembic.ini
├── alembic/
│ ├── env.py
│ └── versions/
├── app/
│ ├── **init**.py
│ ├── main.py # Entry point NiceGUI
│ ├── config.py # Configurações centralizadas
│ └── state_machine.py # FSM (Fase 1)
├── core/
│ ├── **init**.py
│ ├── ingestion/ # (Fase 2+)
│ │ └── **init**.py
│ ├── knowledge/ # (Fase 2)
│ │ ├── **init**.py
│ │ └── vector_store.py # Interface Qdrant
│ ├── exercises/ # (Fase 3)
│ │ └── **init**.py
│ ├── essays/ # (Fase 5)
│ │ └── **init**.py
│ ├── simulation/ # (Fase 6)
│ │ └── **init**.py
│ ├── llm/ # (Fase 4)
│ │ └── **init**.py
│ └── persistence/
│ ├── **init**.py
│ ├── database.py # SQLAlchemy models
│ └── cache.py # Cache manager
├── ui/ # (Fase 7)
│ ├── **init**.py
│ ├── components/
│ │ └── **init**.py
│ └── pages/
│ └── **init**.py
├── migration/ # ← FASE 0 (AGORA)
│ ├── **init**.py
│ ├── phase0_extract_chromadb.py
│ ├── phase0_enrich_metadata.py
│ ├── phase0_load_qdrant.py
│ ├── phase0_validate.py
│ └── phase0_run_full_migration.py
├── data/
│ ├── raw_pdfs/ # PDFs originais (manter)
│ ├── processed_pdfs/ # MDs processados (manter)
│ ├── texto_bruto/ # Textos por matéria (manter)
│ ├── migration_export/ # ← Exportação intermediária (NOVO)
│ ├── qdrant_data/ # ← Novo banco vetorial (NOVO)
│ └── sqlite/ # ← Bancos SQLite (NOVO)
│ └── iwinner3.db
├── tests/
│ ├── **init**.py
│ └── test_migration.py
└── scripts/
└── setup_environment.py
