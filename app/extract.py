"""PPT/PDF에서 슬라이드(페이지)별 텍스트를, 워드 심사보고서에서 본문 문단·표 칸을 꺼낸다.

업로드 파일은 디스크에 저장하지 않고 메모리(bytes)에서 바로 읽는다.
"""

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

SLIDE_FORMATS = {".pptx", ".pdf"}

MSG_BAD_FORMAT = "PPT 또는 PDF 파일만 올릴 수 있습니다"
MSG_NO_TEXT_PDF = "글자를 읽을 수 없는 PDF입니다(스캔/이미지). PPT 파일로 비교해 주세요"
# PRD에 없는 경우(손상된 파일 등)에 쓰는 문구
MSG_UNREADABLE = "파일을 읽지 못했습니다. 파일이 손상되지 않았는지 확인해 주세요."


class ExtractError(Exception):
    """사용자에게 보여 줄 문구를 담은 추출 오류."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Slide:
    number: int
    title: str
    lines: list[str] = field(default_factory=list)


def file_format(filename: str) -> str:
    """확장자를 소문자로 돌려준다 (예: '.pptx')."""
    return Path(filename or "").suffix.lower()


def extract_slides(filename: str, data: bytes) -> list[Slide]:
    """파일 형식에 맞게 슬라이드 목록을 꺼낸다."""
    fmt = file_format(filename)
    if fmt not in SLIDE_FORMATS:
        raise ExtractError(MSG_BAD_FORMAT)
    try:
        slides = extract_pptx(data) if fmt == ".pptx" else extract_pdf(data)
    except ExtractError:
        raise
    except Exception as exc:
        raise ExtractError(MSG_UNREADABLE) from exc
    if fmt == ".pdf" and not any(s.lines for s in slides):
        raise ExtractError(MSG_NO_TEXT_PDF)
    return slides


def normalize_line(text: str) -> str:
    """줄바꿈·탭·연속 공백을 공백 하나로 바꾸고 앞뒤 공백을 지운다."""
    return re.sub(r"\s+", " ", text).strip()


def clean_lines(texts) -> list[str]:
    """정리한 뒤 빈 줄은 뺀다."""
    lines = (normalize_line(t) for t in texts)
    return [line for line in lines if line]


# ---------- PPT ----------

def extract_pptx(data: bytes) -> list[Slide]:
    prs = Presentation(io.BytesIO(data))
    return [pptx_slide(number, slide) for number, slide in enumerate(prs.slides, start=1)]


def pptx_slide(number: int, slide) -> Slide:
    lines = clean_lines(t for shape in iter_shapes(slide.shapes) for t in shape_texts(shape))
    title_shape = slide.shapes.title
    title = normalize_line(title_shape.text_frame.text) if title_shape is not None else ""
    return Slide(number, title or (lines[0] if lines else ""), lines)


def iter_shapes(shapes):
    """그룹 안의 도형까지 펼쳐서 차례로 돌려준다."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(shape.shapes)
        else:
            yield shape


def shape_texts(shape) -> list[str]:
    """도형 하나의 텍스트: 글상자는 문단별, 표는 칸별."""
    if shape.has_text_frame:
        return [p.text for p in shape.text_frame.paragraphs]
    if getattr(shape, "has_table", False) and shape.has_table:
        return table_texts(shape.table)
    return []


def table_texts(table) -> list[str]:
    """표의 칸을 행 순서대로 꺼낸다. 병합으로 가려진 칸은 뺀다."""
    return [cell.text for row in table.rows for cell in row.cells if not cell.is_spanned]


# ---------- 워드 심사보고서 (F2) ----------

@dataclass
class ReportBlock:
    """심사보고서의 본문 문단 하나 또는 표 칸 하나."""
    id: str        # 본문 "P3", 표 칸 "T1-0-2" (표 번호-행-열)
    kind: str      # "body" 또는 "table"
    text: str
    paragraph: int | None = None  # 본문이면 document.paragraphs 번호
    table: int | None = None      # 표 칸이면 표 번호 (1부터)


def read_report(data: bytes) -> list[ReportBlock]:
    """본문 문단과 표를 문서 순서대로 읽는다. 빈 문단·빈 칸은 뺀다."""
    doc = Document(io.BytesIO(data))
    blocks, paragraph_no, table_no = [], 0, 0
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text
            if text.strip():
                blocks.append(ReportBlock(f"P{paragraph_no}", "body", text, paragraph=paragraph_no))
            paragraph_no += 1
        elif tag == "tbl":
            table_no += 1
            blocks.extend(table_blocks(Table(child, doc), table_no))
    return blocks


def table_blocks(table, table_no: int) -> list[ReportBlock]:
    """표 칸을 행·열 순서로. 병합된 칸은 한 번만."""
    # 병합된 칸은 같은 w:tc 요소로 여러 번 나온다. 요소 자체를 담아 두어야 같은 칸인지 알 수 있다
    # (id() 값은 객체가 사라지면 다시 쓰일 수 있어 다른 칸을 같은 칸으로 착각한다)
    blocks, seen = [], set()
    for r, row in enumerate(table.rows):
        for c, cell in enumerate(row.cells):
            if cell._tc in seen or not cell.text.strip():
                continue
            seen.add(cell._tc)
            text = normalize_line(cell.text)
            blocks.append(ReportBlock(f"T{table_no}-{r}-{c}", "table", text, table=table_no))
    return blocks


# ---------- PDF ----------

def extract_pdf(data: bytes) -> list[Slide]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [pdf_page(number, page) for number, page in enumerate(pdf.pages, start=1)]


def pdf_page(number: int, page) -> Slide:
    lines = clean_lines((page.extract_text() or "").splitlines())
    return Slide(number, lines[0] if lines else "", lines)
