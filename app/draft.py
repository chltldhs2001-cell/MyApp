"""F5 심사보고서 초안: 양식 워드에서 목차를 읽고, 초안 내용을 새 워드로 만든다 (AI 없음).

양식 파일은 메모리에서만 읽고 바꾸지 않는다. 초안 워드는 양식을 복사한 새 문서에
본문을 비우고 양식의 제목·본문 스타일로 다시 쓴다.
"""

import io
import re
from dataclasses import dataclass, field

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn

MSG_NO_HEADINGS = "양식에서 목차(제목)를 찾지 못했습니다. 제목 스타일이 적용된 심사보고서를 올려 주세요"

HEADING_NAME_RE = re.compile(r"^(?:heading|제목)\s*(\d)$", re.IGNORECASE)
TITLE_NAMES = {"title", "제목"}
TODO_RE = re.compile(r"\[확인 필요[^\]]*\]")
SAMPLE_COUNT = 2      # 목차마다 문체 참고용으로 보낼 문단 수
SAMPLE_CHARS = 200    # 참고 문단 하나의 최대 글자 수


class TemplateError(Exception):
    """양식을 쓸 수 없다 (목차 없음 등). message는 화면 문구."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Section:
    id: int
    heading: str
    level: int
    samples: list[str] = field(default_factory=list)


@dataclass
class Template:
    sections: list[Section]
    heading_styles: dict = field(default_factory=dict)  # 수준 → 스타일
    body_style: object = None
    title_style: object = None


# ---------- 양식 읽기 ----------

def read_template(data: bytes) -> Template:
    """양식 워드에서 목차와 스타일을 읽는다. 목차가 없으면 TemplateError."""
    template = parse_template(Document(io.BytesIO(data)))
    if not template.sections:
        raise TemplateError(MSG_NO_HEADINGS)
    return template


def parse_template(doc) -> Template:
    template = Template(sections=[])
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text:
            add_template_paragraph(template, paragraph, text)
    return template


def add_template_paragraph(template: Template, paragraph, text: str) -> None:
    """문단 하나를 제목·목차·본문 중 하나로 분류해 양식에 넣는다."""
    if is_title(paragraph):
        template.title_style = template.title_style or paragraph.style
        return
    level = heading_level(paragraph)
    if level is not None:
        template.heading_styles.setdefault(level, paragraph.style)
        template.sections.append(Section(len(template.sections), text, level))
        return
    template.body_style = template.body_style or paragraph.style
    if template.sections and len(template.sections[-1].samples) < SAMPLE_COUNT:
        template.sections[-1].samples.append(text[:SAMPLE_CHARS])


def is_title(paragraph) -> bool:
    return style_name(paragraph).lower() in TITLE_NAMES


def heading_level(paragraph) -> int | None:
    """제목 스타일(제목 1·Heading 1 등)이면 수준, 아니면 None. 개요 수준도 본다."""
    match = HEADING_NAME_RE.match(style_name(paragraph))
    if match:
        return int(match.group(1))
    outline = paragraph._p.find(f"{qn('w:pPr')}/{qn('w:outlineLvl')}")
    if outline is not None:
        value = int(outline.get(qn("w:val")))
        return value + 1 if value < 9 else None  # 9는 '본문'
    return None


def style_name(paragraph) -> str:
    return (paragraph.style.name or "").strip() if paragraph.style is not None else ""


def template_to_json(template: Template) -> list[dict]:
    return [{"id": s.id, "heading": s.heading, "level": s.level} for s in template.sections]


# ---------- 초안 정리 ----------

def count_todo(sections: list[dict]) -> int:
    """'[확인 필요: …]' 개수."""
    return sum(len(TODO_RE.findall(p["text"])) for s in sections for p in s["paragraphs"])


def summarize(sections: list[dict]) -> dict:
    return {"sections": len(sections), "todo": count_todo(sections)}


# ---------- 초안 워드 만들기 ----------

def build_draft_docx(template_data: bytes, draft: dict) -> bytes:
    """양식의 스타일로 초안을 쓴 새 워드. draft = {title, sections: [{heading, level, paragraphs: [{text}]}]}"""
    doc = Document(io.BytesIO(template_data))
    template = parse_template(doc)
    clear_body(doc)
    if draft.get("title"):
        write_title(doc, template, draft["title"])
    for section in draft["sections"]:
        doc.add_paragraph(section["heading"], style=heading_style(template, section["level"]))
        for paragraph in section["paragraphs"]:
            write_body(doc, template, paragraph["text"])
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def clear_body(doc) -> None:
    """본문(문단·표)을 모두 지운다. 쪽 설정(sectPr)은 남긴다."""
    body = doc.element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def heading_style(template: Template, level: int):
    """그 수준의 양식 제목 스타일. 없으면 가장 가까운 수준."""
    if level in template.heading_styles:
        return template.heading_styles[level]
    nearest = min(template.heading_styles, key=lambda known: abs(known - level), default=None)
    return template.heading_styles.get(nearest)


def write_title(doc, template: Template, title: str) -> None:
    paragraph = doc.add_paragraph(style=template.title_style or template.body_style)
    run = paragraph.add_run(title)
    if template.title_style is None:
        run.bold = True


def write_body(doc, template: Template, text: str) -> None:
    """본문 문단. '[확인 필요: …]'는 노란 형광펜으로 표시한다."""
    paragraph = doc.add_paragraph(style=template.body_style)
    pos = 0
    for match in TODO_RE.finditer(text):
        if match.start() > pos:
            paragraph.add_run(text[pos:match.start()])
        paragraph.add_run(match.group()).font.highlight_color = WD_COLOR_INDEX.YELLOW
        pos = match.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])
