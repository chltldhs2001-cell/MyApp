"""테스트용 가짜(더미) 심의보고서 파일을 만든다. 실제 딜 자료가 아니다.

직접 실행하면 tests/dummy/ 에 old.pptx, new.pptx, report.docx, template.docx 를 만든다 (화면에서 직접 올려 보기용).
    .venv\\Scripts\\python.exe -m tests.dummy_files
"""

import io
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt

# 슬라이드 정의: title, texts(본문 글상자 문단), table(행 목록), group(그룹 안 글상자)
OLD_DECK = [
    {"title": "가상 물류센터 PF 심의보고서", "texts": ["작성: 영업1팀(가상)", "2026년 11월"]},
    {"title": "사업 개요", "texts": [
        "사업명: 가상 물류센터 개발사업",
        "대상지: 경기도 가상시 물류로 1",
        "연면적 45,000㎡",
        "총 사업비 1,200억원",
    ]},
    {"title": "자금 조달 구조", "table": [
        ["구분", "금액(억원)", "비율"],
        ["선순위", "800", "66.7%"],
        ["중순위", "200", "16.7%"],
        ["자기자본", "200", "16.7%"],
    ]},
    {"title": "주요 리스크", "texts": [
        "임차인 확보 지연 가능성이 있음",
        "공사비 상승 위험은 시공사 책임준공으로 완화",
    ], "group": ["시공사: 가상건설(주)"]},
    {"title": "결론", "texts": ["본 건은 담보 가치가 충분하여 승인을 요청함"]},
]

NEW_DECK = [
    {"title": "가상 물류센터 PF 심의보고서", "texts": ["작성: 영업1팀(가상)", "2026년 12월"]},
    {"title": "사업 개요", "texts": [
        "사업명: 가상 물류센터 개발사업",
        "대상지: 경기도 가상시 물류로 1",
        "연면적 47,500㎡",
        "총 사업비 1,350억원",
        "준공 예정: 2028년 6월",
    ]},
    {"title": "시장 현황", "texts": [
        "수도권 물류센터 공실률 8.2%",
        "최근 3년 신규 공급 증가세",
    ]},
    {"title": "자금 조달 구조", "table": [
        ["구분", "금액(억원)", "비율"],
        ["선순위", "950", "70.4%"],
        ["중순위", "200", "14.8%"],
        ["자기자본", "200", "14.8%"],
    ]},
    {"title": "주요 리스크", "texts": [
        "임차인 확보 지연 가능성이 있으나 LOI 2건을 확보함",
        "공사비 상승 위험은 시공사 책임준공으로 완화",
    ], "group": ["시공사: 가상건설(주)"]},
    {"title": "결론", "texts": ["본 건은 담보 가치가 충분하고 임차 수요가 확인되어 승인을 요청함"]},
]


# ---------- PPT ----------

def build_pptx(deck: list[dict]) -> bytes:
    prs = Presentation()
    layout = prs.slide_layouts[5]  # 제목만 있는 레이아웃
    for spec in deck:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = spec["title"]
        add_texts(slide, spec.get("texts", []))
        add_table(slide, spec.get("table"))
        add_group(slide, spec.get("group"))
    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def add_texts(slide, texts: list[str]) -> None:
    if not texts:
        return
    frame = slide.shapes.add_textbox(Inches(0.5), Inches(1.6), Inches(9), Inches(3)).text_frame
    frame.text = texts[0]
    for text in texts[1:]:
        frame.add_paragraph().text = text


def add_table(slide, rows: list[list[str]] | None) -> None:
    if not rows:
        return
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Inches(0.5), Inches(1.6), Inches(9), Inches(2))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            shape.table.cell(r, c).text = value


def add_group(slide, texts: list[str] | None) -> None:
    if not texts:
        return
    group = slide.shapes.add_group_shape()
    for k, text in enumerate(texts):
        box = group.shapes.add_textbox(Inches(0.5), Inches(5 + k * 0.4), Inches(5), Inches(0.4))
        box.text_frame.text = text
        box.text_frame.paragraphs[0].runs[0].font.size = Pt(12)


# ---------- PDF (영문만, 외부 라이브러리 없이 직접 작성) ----------

def build_pdf(pages: list[list[str]]) -> bytes:
    """페이지마다 영문 줄을 적은 최소 PDF. 빈 목록이면 글자 없는 페이지."""
    count = len(pages)
    page_ids = [4 + 2 * k for k in range(count)]
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {count} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for k, lines in enumerate(pages):
        stream = pdf_text_stream(lines)
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_ids[k] + 1} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    return pdf_bytes(objects)


def pdf_text_stream(lines: list[str]) -> str:
    parts = []
    for k, line in enumerate(lines):
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        parts.append(f"BT /F1 14 Tf 72 {720 - k * 24} Td ({safe}) Tj ET")
    return "\n".join(parts)


def pdf_bytes(objects: list[str]) -> bytes:
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("latin-1")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode("latin-1")
    return out


# ---------- 워드 (가짜 심사보고서) ----------

# 문단: 문자열이면 한 run, 목록이면 [(글자, 굵게 여부), ...] 여러 run
REPORT_PARAGRAPHS = [
    "가상 물류센터 PF 심사보고서",
    "",
    "본 건은 경기도 가상시에 물류센터를 개발하는 사업으로 총 사업비는 1,200억원임.",
    [("대주단은 ", False), ("선순위 800억원", True), ("을 대출함. 금리는 연 5.5%임.", False)],
    "임차인 확보 지연 가능성이 있음. 시공사는 책임준공을 확약함.",
    "본 사업은 수도권 남부의 물류 수요 증가와 주요 고속도로 접근성, 그리고 인근 산업단지 입주 기업들의 "
    "배송 거점 수요와 최근 3년간 수도권 물류센터 평균 임대료 상승 추세를 함께 고려할 때 "
    "안정적인 임차 수요가 예상되며 준공 후 2년 이내 임대율 90% 이상을 달성할 수 "
    "있을 것으로 판단되고 이에 따라 대출 원리금 상환 재원도 충분히 확보될 것으로 예상되어 승인을 요청함.",
]
REPORT_TABLE = [["구분", "금액"], ["선순위", "800억원으로 구성"]]


def build_docx(paragraphs=REPORT_PARAGRAPHS, table=REPORT_TABLE) -> bytes:
    from docx import Document

    doc = Document()
    for spec in paragraphs:
        paragraph = doc.add_paragraph()
        for text, bold in ([(spec, False)] if isinstance(spec, str) else spec):
            if text:
                paragraph.add_run(text).bold = bold
    if table:
        shape = doc.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                shape.cell(r, c).text = value
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# ---------- 워드 (가짜 양식 심사보고서, F5) ----------
# 다른 가짜 딜(오피스)의 보고서. 목차는 제목 스타일, 본문은 일반 문단.
# (수준, 글) — 수준 0은 문서 제목(Title), 1·2는 제목 1·2, None은 본문
TEMPLATE_SPEC = [
    (0, "가상 오피스 리파이낸싱 심사보고서"),
    (1, "1. 사업 개요"),
    (None, "본 건은 서울시 가상구 오피스 빌딩의 기존 대출을 상환하기 위한 리파이낸싱 건임."),
    (None, "대상 건물은 지상 20층 규모이며 2015년 준공됨."),
    (1, "2. 자금 조달 구조"),
    (None, "선순위 대출 500억원과 자기자본 150억원으로 구성됨."),
    (1, "3. 시장 현황"),
    (2, "3.1 임대 시장"),
    (None, "가상구 오피스 공실률은 5.1% 수준임."),
    (1, "4. 주요 리스크"),
    (None, "주요 임차인의 계약 만기가 2027년에 집중됨."),
    (1, "5. 차주 및 보증인"),
    (None, "차주는 가상자산운용이 설정한 부동산 펀드임."),
    (1, "6. 심사 의견"),
    (None, "담보 가치와 임대 수익을 고려할 때 상환 가능성이 높아 승인을 요청함."),
]


def build_template_docx(spec=TEMPLATE_SPEC) -> bytes:
    from docx import Document

    doc = Document()
    for level, text in spec:
        if level == 0:
            doc.add_paragraph(text, style="Title")
        elif level is None:
            doc.add_paragraph(text)
        else:
            doc.add_heading(text, level=level)
    doc.add_table(rows=1, cols=2).cell(0, 0).text = "양식 표 (초안에는 넣지 않음)"
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def write_dummy_files() -> Path:
    folder = Path(__file__).resolve().parent / "dummy"
    folder.mkdir(exist_ok=True)
    (folder / "old.pptx").write_bytes(build_pptx(OLD_DECK))
    (folder / "new.pptx").write_bytes(build_pptx(NEW_DECK))
    (folder / "report.docx").write_bytes(build_docx())
    (folder / "template.docx").write_bytes(build_template_docx())
    return folder


if __name__ == "__main__":
    print(f"더미 파일을 만들었습니다: {write_dummy_files()}")
