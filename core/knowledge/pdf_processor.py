# projeto_winner/core/knowledge/pdf_processor.py
r"""
PDF Processor — converte PDF em arquivo .md estruturado.

Pipeline:
  1. Extrai imagens únicas (PyMuPDF)
  2. Filtra imagens por dimensão/complexidade
  3. Descreve imagens com GPT-4o-mini (VLM)
  4. Extrai texto com hierarquia por tamanho de fonte (#, ##, ###)
  5. Limpa ruído de apostilas
  6. Gera arquivo .md em data/texto_bruto/
"""

import os
import re
import shutil
import json
import hashlib
import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from collections import defaultdict

import fitz  # PyMuPDF
from openai import OpenAI
import base64

logger = logging.getLogger(__name__)

# ============================================================
# DIRETÓRIOS
# ============================================================
RAW_PDF_DIR      = Path("data/raw_pdfs")
PROCESSED_PDF_DIR = Path("data/processed_pdfs")
MD_OUTPUT_DIR    = Path("data/texto_bruto")
IMAGES_DIR       = Path("data/images")
REVIEW_DIR = Path("data/review")

# ============================================================
# FILTRO DE IMAGENS
# ============================================================
FILTER_CONFIG = {
    "min_width":       250,
    "min_height":      200,
    "min_aspect_ratio": 0.3,
    "max_aspect_ratio": 4.0,
    "min_complexity":  800.0,
}

# ============================================================
# PADRÕES DE RUÍDO (apostilas Estratégia Concursos etc.)
# ============================================================
NOISE_PATTERNS = [
    re.compile(r'^\s*[\d-]+ - NILO SILVA NETO.*',           re.MULTILINE),
    re.compile(r'^\s*\d{9,15}\s*-\s*[A-Z\s]+\s*$',         re.MULTILINE),
    re.compile(r'Celso Natale.*|Luciana de Paula Marinho.*', re.IGNORECASE),
    re.compile(r'Equipe AFO.*|Direito Financeiro Estratégia Concursos.*', re.IGNORECASE),
    re.compile(r'Equipe Exatas Estratégia Concursos.*',      re.IGNORECASE),
    re.compile(r'Aula \d{2}.*',                              re.IGNORECASE),
    re.compile(r'BACEN - Noções de Lógica e Estatística.*',  re.IGNORECASE),
    re.compile(r'CNU - Finanças Públicas - 2024 \(Pós-Edital\).*', re.IGNORECASE),
    re.compile(r'www\.estrategiaconcursos\.com\.br.*',       re.IGNORECASE),
    re.compile(r'^\s*\d{1,4}\s*$',                          re.MULTILINE),
    re.compile(r'^\.{3,}$',                                  re.MULTILINE),
    re.compile(r'Autor:.*?\d{2} de \w+ de \d{4}',           re.DOTALL | re.IGNORECASE),
    re.compile(r'==\w+==',                                   re.MULTILINE),
]


# ============================================================
# FUNÇÕES AUXILIARES
# ============================================================

def compute_file_hash(file_path: Path) -> str:
    """Calcula SHA-256 do arquivo para controle de versão."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def clean_noise(text: str) -> str:
    """Remove ruídos comuns de apostilas concurseiras."""
    for pattern in NOISE_PATTERNS:
        text = pattern.sub("", text)
    text = re.sub(r'\n\s*\n\s*\n+', '\n\n', text)
    return text.strip()


def optimize_line_breaks(text: str) -> str:
    """Concatena linhas de parágrafo, preserva títulos e blocos especiais."""
    lines = text.split('\n')
    optimized = []
    buffer = ""

    for line in lines:
        stripped = line.strip()
        is_special = (
            not stripped
            or stripped.startswith('#')
            or stripped.startswith('---')
            or stripped.startswith('**PÁGINA')
            or stripped.startswith('![')
            or stripped.startswith('**[ANÁLISE')
            or stripped.startswith('**[FIM')
        )
        if is_special:
            if buffer:
                optimized.append(buffer)
                buffer = ""
            optimized.append(line)
        else:
            buffer = (buffer + " " + stripped).strip() if buffer else stripped

    if buffer:
        optimized.append(buffer)

def _read_selected_images_from_review_md(subject_name: str) -> Optional[set]:
    """
    Lê data/review/<subject>/review.md e retorna um set com os nomes das imagens
    marcadas como selecionadas com '- [x] **nome** ...' (case-insensitive).
    Retorna None se o review.md não existir ou se nada estiver marcado.
    """
    review_md = REVIEW_DIR / subject_name / "review.md"
    if not review_md.exists():
        return None

    text = review_md.read_text(encoding="utf-8", errors="ignore")
    selected = set()

    # Formato gerado: - [ ] **page001_xref12.png** | ...
    # Usuário marca:  - [x] **page001_xref12.png** | ...
    pattern = re.compile(r"^\s*-\s*\[(x|X)\]\s*\*\*(.+?)\*\*", re.MULTILINE)
    for m in pattern.finditer(text):
        name = (m.group(2) or "").strip()
        if name:
            selected.add(name)

    return selected or None



# ============================================================
# EXTRAÇÃO DE IMAGENS
# ============================================================

def extract_images_from_pdf(pdf_path: Path, output_dir: Path) -> List[Dict]:
    """Extrai imagens únicas do PDF, salva em output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    images_meta = []
    seen_xrefs = set()

    for page_num in range(len(doc)):
        page = doc[page_num]
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)

            try:
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                ext = base_image["ext"]
                width = base_image.get("width", 0)
                height = base_image.get("height", 0)

                img_name = f"page{page_num+1:03d}_xref{xref}.{ext}"
                img_path = output_dir / img_name

                with open(img_path, "wb") as f:
                    f.write(image_bytes)

                # Tenta obter bbox da imagem na página
                bbox = [0, 0, 0, 0]
                for item in page.get_image_info():
                    if item.get("xref") == xref:
                        r = item.get("bbox") or item.get("rect", [0, 0, 0, 0])
                        bbox = list(r)
                        break

                images_meta.append({
                    "image_path": str(img_path),
                    "page_num": page_num,
                    "xref": xref,
                    "width": width,
                    "height": height,
                    "bbox": bbox,
                })
            except Exception as e:
                logger.warning(f"Erro ao extrair imagem xref={xref}: {e}")

    doc.close()
    logger.info(f"[PDF Processor] {len(images_meta)} imagens extraídas de '{pdf_path.name}'")
    return images_meta


def filter_images(images: List[Dict], config: Dict) -> List[Dict]:
    """Filtra imagens por dimensão e proporção."""
    filtered = []
    for img in images:
        w = img.get("width", 0)
        h = img.get("height", 0)
        if w < config["min_width"] or h < config["min_height"]:
            continue
        if h == 0:
            continue
        ratio = w / h
        if ratio < config["min_aspect_ratio"] or ratio > config["max_aspect_ratio"]:
            continue
        # Complexidade aproximada (área de pixels)
        complexity = w * h
        if complexity < config["min_complexity"]:
            continue
        filtered.append(img)
    logger.info(f"[PDF Processor] {len(filtered)}/{len(images)} imagens após filtragem")
    return filtered


# ============================================================
# DESCRIÇÃO DE IMAGENS — GPT-4o-mini VLM
# ============================================================

def describe_image_with_vlm(image_path: str, api_key: str) -> str:
    """Descreve uma imagem usando GPT-4o-mini (VLM)."""
    try:
        client = OpenAI(api_key=api_key)
        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode("utf-8")

        ext = Path(image_path).suffix.lstrip(".").lower()
        mime = f"image/{ext}" if ext in ("png", "jpg", "jpeg", "gif", "webp") else "image/png"

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Você é um assistente especializado em materiais de estudo "
                                "para concursos públicos brasileiros. Analise esta imagem e "
                                "forneça uma descrição detalhada e objetiva do seu conteúdo, "
                                "focando em: gráficos, tabelas, diagramas, fórmulas, mapas "
                                "ou qualquer conteúdo relevante para estudo. "
                                "Seja preciso e use linguagem técnica quando apropriado."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{image_data}"},
                        },
                    ],
                }
            ],
            max_tokens=1024,
        )
        return response.choices[0].message.content or ""
    except Exception as e:
        logger.warning(f"[VLM] Erro ao descrever '{image_path}': {e}")
        return ""


def describe_images(
    images: List[Dict],
    api_key: str,
    progress_callback=None,
) -> Dict[str, str]:
    """Descreve todas as imagens filtradas. Retorna {image_name: description}."""
    descriptions = {}
    total = len(images)
    for i, img_meta in enumerate(images, 1):
        img_path = img_meta.get("image_path", "")
        if not img_path:
            continue
        img_name = Path(img_path).name
        logger.info(f"[VLM] Descrevendo {i}/{total}: {img_name}")
        if progress_callback:
            progress_callback(i, total, img_name)
        desc = describe_image_with_vlm(img_path, api_key)
        if desc:
            descriptions[img_name] = desc
    logger.info(f"[VLM] {len(descriptions)} imagens descritas com sucesso.")
    return descriptions


# ============================================================
# EXTRAÇÃO DE TEXTO COM HIERARQUIA
# ============================================================

def extract_structured_text(pdf_path: Path) -> List[Dict]:
    """
    Extrai texto linha por linha com detecção de hierarquia por tamanho de fonte.
    Retorna lista de blocos: {page_num, text, markdown_prefix, y_position, font_size}
    """
    doc = fitz.open(pdf_path)
    structured_blocks = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        text_dict = page.get_text("dict")

        # Coleta tamanhos de fonte da página
        font_sizes = [
            span.get("size", 10)
            for block in text_dict.get("blocks", [])
            if block.get("type") == 0
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        ]

        if not font_sizes:
            continue

        max_font = max(font_sizes)
        avg_font = sum(font_sizes) / len(font_sizes)

        H1_THRESHOLD = max_font * 0.90
        H2_THRESHOLD = avg_font * 1.25
        H3_THRESHOLD = avg_font * 1.10

        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                line_text = "".join(
                    span["text"] for span in line.get("spans", [])
                )
                if not line_text.strip():
                    continue

                first_span = line.get("spans", [{}])[0]
                font_size = first_span.get("size", avg_font)
                y_position = line.get("bbox", [0, 0, 0, 0])[1]

                if font_size >= H1_THRESHOLD:
                    prefix = "# "
                elif font_size >= H2_THRESHOLD:
                    prefix = "## "
                elif font_size >= H3_THRESHOLD:
                    prefix = "### "
                else:
                    prefix = ""

                structured_blocks.append({
                    "page_num":        page_num,
                    "text":            line_text,
                    "markdown_prefix": prefix,
                    "y_position":      y_position,
                    "font_size":       font_size,
                })

    doc.close()
    logger.info(f"[PDF Processor] {len(structured_blocks)} linhas extraídas de '{pdf_path.name}'")
    return structured_blocks


def detect_pages_with_text(pdf_path: Path) -> Dict[int, bool]:
    """Detecta páginas com texto significativo (>50 chars após limpeza)."""
    doc = fitz.open(pdf_path)
    result = {}
    for page_num in range(len(doc)):
        text = doc[page_num].get_text("text").strip()
        result[page_num] = len(clean_noise(text)) > 50
    doc.close()
    return result


def redistribute_images(
    images: List[Dict],
    pages_with_text: Dict[int, bool],
) -> List[Dict]:
    """Move imagens de páginas sem texto para a próxima página com texto."""
    redistributed = []
    max_page = max(pages_with_text.keys()) if pages_with_text else 0

    for img in images:
        page_num = img.get("page_num", 0)
        if not pages_with_text.get(page_num, True):
            next_page = next(
                (p for p in range(page_num + 1, max_page + 1)
                 if pages_with_text.get(p, False)),
                None,
            )
            if next_page is not None:
                img = {**img, "page_num": next_page, "bbox": [0, 0, 0, 0]}
        redistributed.append(img)
    return redistributed


# ============================================================
# MONTAGEM DO MARKDOWN FINAL
# ============================================================

def build_markdown(
    structured_content: List[Dict],
    images: List[Dict],
    descriptions: Dict[str, str],
) -> str:
    """Monta o conteúdo .md final intercalando texto e imagens."""
    # Mapa de imagens por página, ordenado por Y
    image_map: Dict[int, List[Dict]] = defaultdict(list)
    for img in images:
        page_num = img.get("page_num", 0)
        img_path = img.get("image_path", "")
        if not img_path:
            continue
        img_name = Path(img_path).name
        image_map[page_num].append({
            "name":        img_name,
            "path":        img_path.replace(os.sep, "/"),
            "description": descriptions.get(img_name, ""),
            "y_position":  img.get("bbox", [0, 0, 0, 0])[1],
        })
    for page_num in image_map:
        image_map[page_num].sort(key=lambda x: x["y_position"])

    lines = []
    current_page = -1
    img_idx = 0

    for item in structured_content:
        page_num  = item["page_num"]
        text      = item["text"]
        prefix    = item["markdown_prefix"]
        y_pos     = item["y_position"]

        clean_text = clean_noise(text)
        if not clean_text:
            continue

        if page_num != current_page:
            current_page = page_num
            img_idx = 0
            lines.append(f"\n---\n**PÁGINA {page_num + 1}**\n---\n")

        # Insere imagens posicionadas acima do texto atual
        if page_num in image_map:
            while img_idx < len(image_map[page_num]):
                img_data = image_map[page_num][img_idx]
                if img_data["y_position"] <= y_pos:
                    lines.append(f"\n![{img_data['name']}]({img_data['path']})\n")
                    if img_data["description"]:
                        lines.append("**[ANÁLISE VLM — GPT-4o-mini]**\n")
                        lines.append(f"{img_data['description']}\n")
                        lines.append("**[FIM DA ANÁLISE]**\n")
                    img_idx += 1
                else:
                    break

        lines.append(f"{prefix}{clean_text}\n")

    # Imagens restantes da última página
    if current_page in image_map:
        while img_idx < len(image_map[current_page]):
            img_data = image_map[current_page][img_idx]
            lines.append(f"\n![{img_data['name']}]({img_data['path']})\n")
            if img_data["description"]:
                lines.append("**[ANÁLISE VLM — GPT-4o-mini]**\n")
                lines.append(f"{img_data['description']}\n")
                lines.append("**[FIM DA ANÁLISE]**\n")
            img_idx += 1

    markdown = "\n".join(lines)
    return optimize_line_breaks(markdown)


# ============================================================
# FUNÇÃO PRINCIPAL
# ============================================================
def _write_review_files(subject_name: str, images: List[Dict]) -> Path:
    """
    Cria um review.md com links para as imagens extraídas/filtradas.
    Usuário marca [x] nas imagens a manter.
    Retorna o caminho do review.md
    """
    out_dir = REVIEW_DIR / subject_name
    out_dir.mkdir(parents=True, exist_ok=True)

    review_md = out_dir / "review.md"
    selected_txt = out_dir / "selected_images.txt"

    lines = []
    lines.append(f"# Revisão de imagens — {subject_name}\n")
    lines.append("Marque com `[x]` as imagens que DEVEM ser descritas/ingeridas.\n")
    lines.append(f"Arquivo de seleção: `{selected_txt.as_posix()}`\n")
    lines.append("---\n")

    # checklist + preview
    for img in images:
        img_path = (img.get("image_path") or "").replace(os.sep, "/")
        name = Path(img_path).name
        page = (img.get("page_num", 0) + 1)
        w = img.get("width", 0)
        h = img.get("height", 0)
        bbox = img.get("bbox", [0, 0, 0, 0])

        lines.append(f"- [ ] **{name}** | pág {page} | {w}x{h} | bbox={bbox}\n")
        lines.append(f"  \n  ![]({img_path})\n")

    review_md.write_text("\n".join(lines), encoding="utf-8")

    # cria selected_images.txt vazio se não existir (pra facilitar)
    if not selected_txt.exists():
        selected_txt.write_text("", encoding="utf-8")

    return review_md


def _read_selected_images(subject_name: str) -> Optional[set]:
    """
    Lê data/review/<subject>/selected_images.txt com um nome de arquivo por linha.
    Retorna set(names) ou None se arquivo não existir/estiver vazio.
    """
    selected_txt = REVIEW_DIR / subject_name / "selected_images.txt"
    if not selected_txt.exists():
        return None
    content = selected_txt.read_text(encoding="utf-8").strip()
    if not content:
        return None
    names = set()
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.add(line)
    return names


def _apply_selection(images: List[Dict], selected_names: Optional[set]) -> List[Dict]:
    """Filtra images mantendo apenas as que estão em selected_names (se fornecido)."""
    if not selected_names:
        return images
    out = []
    for img in images:
        img_path = img.get("image_path", "")
        name = Path(img_path).name if img_path else ""
        if name in selected_names:
            out.append(img)
    logger.info(f"[PDF Processor] Seleção manual: {len(out)}/{len(images)} imagens mantidas.")
    return out


def process_pdf(
    pdf_path: Path,
    openai_api_key: str,
    progress_callback=None,
    review_mode: bool = False,
) -> Tuple[Optional[Path], str]:

    """
    Processa um PDF completo e gera o arquivo .md correspondente.

    Args:
        pdf_path:        Caminho do PDF em data/raw_pdfs/
        openai_api_key:  Chave da OpenAI para o VLM
        progress_callback: função(etapa: str, pct: float) para UI

    Returns:
        (md_path, file_hash) em sucesso, ou (None, "") em falha.
    """
    def _progress(etapa: str, pct: float):
        if progress_callback:
            progress_callback(etapa, pct)
        logger.info(f"[PDF Processor] {etapa} ({pct:.0%})")

    subject_name  = pdf_path.stem
    output_img_dir = IMAGES_DIR / subject_name
    output_md_path = MD_OUTPUT_DIR / f"{subject_name}.md"
    MD_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        file_hash = compute_file_hash(pdf_path)

        # ETAPA 1 — Extrair imagens
        _progress("Extraindo imagens...", 0.10)
        all_images = extract_images_from_pdf(pdf_path, output_img_dir)

        # ETAPA 2 — Filtrar imagens
        _progress("Filtrando imagens...", 0.20)
        filtered = filter_images(all_images, FILTER_CONFIG)
        # Se estiver em modo revisão, gera arquivo para curadoria e PARA aqui
        if review_mode:
            _progress("Gerando arquivo de revisão de imagens...", 0.23)
            review_path = _write_review_files(subject_name, filtered)
            logger.info(f"[PDF Processor] Review gerado em: {review_path}")
            return None, file_hash  # não gera md nem move PDF

        

        # ETAPA 3 — Descrever imagens (VLM)
        selected = _read_selected_images_from_review_md(subject_name)
        filtered = _apply_selection(filtered, selected)




        descriptions = {}
        if filtered:
            def _vlm_progress(i, total, name):
                pct = 0.20 + (i / total) * 0.30
                _progress(f"VLM: {name} ({i}/{total})", pct)

            _progress("Descrevendo imagens com GPT-4o-mini...", 0.25)
            descriptions = describe_images(filtered, openai_api_key, _vlm_progress)

        # ETAPA 4 — Extrair texto estruturado
        _progress("Extraindo texto estruturado...", 0.55)
        structured = extract_structured_text(pdf_path)

        # ETAPA 5 — Redistribuir imagens
        _progress("Ajustando posicionamento de imagens...", 0.65)
        pages_with_text = detect_pages_with_text(pdf_path)
        filtered = redistribute_images(filtered, pages_with_text)

        # ETAPA 6 — Montar Markdown
        _progress("Montando arquivo Markdown...", 0.75)
        markdown_content = build_markdown(structured, filtered, descriptions)

        if not markdown_content:
            logger.error(f"[PDF Processor] Markdown vazio para '{pdf_path.name}'")
            return None, ""

        # ETAPA 7 — Salvar .md
        _progress("Salvando arquivo .md...", 0.90)
        output_md_path.write_text(markdown_content, encoding="utf-8")
        logger.info(f"[PDF Processor] .md salvo: {output_md_path} ({output_md_path.stat().st_size:,} bytes)")

        # ETAPA 8 — Mover PDF para processed
        _progress("Movendo PDF para processados...", 0.95)
        PROCESSED_PDF_DIR.mkdir(parents=True, exist_ok=True)
        dest = PROCESSED_PDF_DIR / pdf_path.name
        shutil.move(str(pdf_path), str(dest))
        logger.info(f"[PDF Processor] PDF movido para: {dest}")

        _progress("Concluído!", 1.0)
        return output_md_path, file_hash

    except Exception as e:
        logger.error(f"[PDF Processor] Erro ao processar '{pdf_path.name}': {e}", exc_info=True)
        return None, ""
