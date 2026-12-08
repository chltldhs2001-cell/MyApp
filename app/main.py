"""FastAPI 앱과 라우트."""

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app import access, ai, compare, db, docx_tracked, draft, extract, style_check

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

# .env는 BOM이 있어도 읽히도록 utf-8-sig로 읽는다
load_dotenv(BASE_DIR / ".env", encoding="utf-8-sig")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버 시작 시 DB를 준비한다."""
    db.init_db()
    yield


app = FastAPI(title="심사보고서 도우미", lifespan=lifespan)


def ok(data):
    """성공 응답 형식."""
    return {"ok": True, "data": data}


def fail(message: str, status: int = 400) -> JSONResponse:
    """실패 응답 형식. message는 화면에 그대로 보여 준다."""
    return JSONResponse({"ok": False, "message": message}, status_code=status)


# PRD에 없는 경우(예상하지 못한 서버 오류)에 쓰는 문구
MSG_SERVER_ERROR = "처리하지 못했습니다. 잠시 후 다시 시도해 주세요."


@app.exception_handler(Exception)
async def on_unexpected_error(request: Request, error: Exception):
    """예상하지 못한 오류도 JSON 형식으로 돌려준다. 파일 내용·키는 로그에 남기지 않는다."""
    logger.error("처리 중 오류: %s %s (%s)", request.method, request.url.path, type(error).__name__)
    return fail(MSG_SERVER_ERROR, status=500)


# ---------- 사용 코드 ----------

MSG_ACCESS_REQUIRED = "사용 코드를 입력해 주세요"
MSG_ACCESS_WRONG = "사용 코드가 맞지 않습니다"
ACCESS_PATH = "/api/access"


@app.middleware("http")
async def require_access(request: Request, call_next):
    """사용 코드를 확인하지 않은 요청은 API를 쓰지 못한다 (화면 파일은 열림)."""
    path = request.url.path
    if path.startswith("/api/") and path != ACCESS_PATH:
        if not access.has_access(request.cookies.get(access.COOKIE_NAME)):
            return fail(MSG_ACCESS_REQUIRED, status=401)
    return await call_next(request)


class AccessIn(BaseModel):
    code: str


@app.get(ACCESS_PATH)
def get_access(request: Request):
    """이미 코드를 확인했는지 (화면이 처음 열릴 때 묻는다)."""
    return ok({"granted": access.has_access(request.cookies.get(access.COOKIE_NAME))})


@app.post(ACCESS_PATH)
def post_access(body: AccessIn, request: Request):
    """코드가 맞으면 30일 동안 기억하는 쿠키를 준다."""
    if not access.check_code(body.code):
        return fail(MSG_ACCESS_WRONG, status=401)
    response = JSONResponse(ok({"granted": True}))
    response.set_cookie(
        access.COOKIE_NAME, access.cookie_token(), max_age=access.COOKIE_MAX_AGE,
        httponly=True, samesite="lax", secure=is_https(request),
    )
    return response


def is_https(request: Request) -> bool:
    """버셀처럼 앞단 서버를 거쳐도 https인지 안다."""
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


@app.get("/api/rules")
def get_rules():
    """스타일 규칙 목록."""
    return ok(db.list_rules())


# ---------- F4 스타일 규칙 관리 ----------

MSG_SAVE_FAILED = "저장하지 못했습니다. 다시 시도해 주세요."
MSG_RULE_PASSWORD_WRONG = "비밀번호가 맞지 않습니다"


@app.exception_handler(RequestValidationError)
async def on_validation_error(request: Request, error: RequestValidationError):
    """규칙 API에 형식이 틀린 값이 오면 PRD 문구로 응답한다."""
    if request.url.path.startswith("/api/rules"):
        return fail(MSG_SAVE_FAILED)
    return await request_validation_exception_handler(request, error)


class RuleIn(BaseModel):
    name: str
    description: str
    threshold: int | None = None
    password: str | None = None  # 수정할 때만 필요


class EnabledIn(BaseModel):
    enabled: bool


def clean_rule_input(body: RuleIn) -> tuple[str, str] | None:
    """앞뒤 공백을 지운 이름·설명. 하나라도 비면 None."""
    name, description = body.name.strip(), body.description.strip()
    return (name, description) if name and description else None


def needs_threshold(rule: dict) -> bool:
    """기준값을 쓰는 규칙인가 (자동 규칙 중 기준값이 있는 것, 예: 문장 길이)."""
    return rule["kind"] == "auto" and rule["threshold"] is not None


def valid_threshold(value: int | None) -> bool:
    return value is not None and value >= 1


@app.post("/api/rules")
def post_rule(body: RuleIn):
    """규칙 추가 (항상 AI 종류)."""
    cleaned = clean_rule_input(body)
    if cleaned is None:
        return fail(MSG_SAVE_FAILED)
    return ok(db.add_ai_rule(*cleaned))


@app.put("/api/rules/{rule_id}")
def put_rule(rule_id: int, body: RuleIn):
    """규칙 수정 (이름, 설명, 자동 규칙의 기준값). 비밀번호가 맞아야 한다."""
    if not access.check_rule_password(body.password):
        return fail(MSG_RULE_PASSWORD_WRONG, status=403)
    rule = db.get_rule(rule_id)
    cleaned = clean_rule_input(body)
    if rule is None or cleaned is None:
        return fail(MSG_SAVE_FAILED)
    if not needs_threshold(rule):
        return ok(db.update_rule(rule_id, *cleaned, None))
    if not valid_threshold(body.threshold):
        return fail(MSG_SAVE_FAILED)
    return ok(db.update_rule(rule_id, *cleaned, body.threshold))


@app.patch("/api/rules/{rule_id}/enabled")
def patch_rule_enabled(rule_id: int, body: EnabledIn):
    """규칙 켜기/끄기."""
    rule = db.set_enabled(rule_id, body.enabled)
    return ok(rule) if rule else fail(MSG_SAVE_FAILED)


class DeleteIn(BaseModel):
    password: str


@app.delete("/api/rules/{rule_id}")
def delete_rule(rule_id: int, body: DeleteIn):
    """규칙 삭제. 비밀번호가 맞아야 한다.
    자동 규칙(기본 2개)은 다시 만들 방법이 없어 지우지 못한다 (끄기만 가능)."""
    if not access.check_rule_password(body.password):
        return fail(MSG_RULE_PASSWORD_WRONG, status=403)
    rule = db.get_rule(rule_id)
    if rule is None or rule["kind"] == "auto":
        return fail(MSG_SAVE_FAILED)
    return ok(None) if db.delete_rule(rule_id) else fail(MSG_SAVE_FAILED)


@app.post("/api/compare")
async def post_compare(old_file: UploadFile, new_file: UploadFile):
    """F1: 이전/새 파일을 비교한다. 파일은 메모리에서만 읽고 저장하지 않는다."""
    try:
        old_slides = await read_slides(old_file)
        new_slides = await read_slides(new_file)
    except extract.ExtractError as error:
        return fail(error.message)
    result = compare.compare_slides(old_slides, new_slides)
    result["has_pdf"] = ".pdf" in {extract.file_format(f.filename) for f in (old_file, new_file)}
    return ok(result)


async def read_slides(upload: UploadFile) -> list[extract.Slide]:
    """업로드 파일을 읽어 슬라이드 목록으로 만든다. 형식이 틀리면 내용을 읽지 않는다."""
    if extract.file_format(upload.filename) not in extract.SLIDE_FORMATS:
        raise extract.ExtractError(extract.MSG_BAD_FORMAT)
    data = await upload.read()
    await upload.close()
    return extract.extract_slides(upload.filename, data)


# ---------- F3 상사 스타일 점검 ----------

MSG_WORD_FORMAT = "워드(.docx) 파일만 올릴 수 있습니다"
# PRD에 없는 경우에 쓰는 문구
MSG_EMPTY_INPUT = "점검할 심사보고서를 올리거나 글을 붙여 넣어 주세요."
MSG_DOWNLOAD_FAILED = "수정본을 만들지 못했습니다. 다시 시도해 주세요."
DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@app.post("/api/check")
async def post_check(file: UploadFile | None = None, text: str | None = Form(None)):
    """F3: 켜진 규칙으로 문장을 점검한다. 워드 또는 붙여넣은 글."""
    try:
        paragraphs = await read_check_input(file, text)
    except extract.ExtractError as error:
        return fail(error.message)
    rules = db.list_rules()
    issues = style_check.auto_issues(paragraphs, rules)
    ai_ok = True
    try:
        # AI 호출은 오래 걸릴 수 있어 별도 스레드에서 돌린다 (서버가 멈추지 않게)
        issues += await run_in_threadpool(ai.check_style_ai, paragraphs, rules)
    except ai.AiError:
        ai_ok = False
    for number, issue in enumerate(issues):
        issue["id"] = number
    return ok({
        "source": "docx" if file else "text",
        "paragraphs": style_check.paragraphs_to_json(paragraphs),
        "issues": issues,
        "summary": style_check.summarize(issues),
        "ai_ok": ai_ok,
        "demo": ai.demo_mode(),  # 키가 없어 AI 대신 예시 제안을 썼는지
    })


async def read_check_input(file: UploadFile | None, text: str | None) -> list:
    """워드 본문 문단 또는 붙여넣은 글을 문단 목록으로 만든다."""
    if file is not None:
        data = await read_docx_upload(file)
        try:
            return style_check.paragraphs_from_docx(data)
        except Exception as error:
            raise extract.ExtractError(extract.MSG_UNREADABLE) from error
    if text and text.strip():
        return style_check.paragraphs_from_text(text)
    raise extract.ExtractError(MSG_EMPTY_INPUT)


async def read_docx_upload(file: UploadFile) -> bytes:
    """.docx만 받아 메모리로 읽는다 (디스크에 저장하지 않음)."""
    if extract.file_format(file.filename) != ".docx":
        raise extract.ExtractError(MSG_WORD_FORMAT)
    data = await file.read()
    await file.close()
    return data


# ---------- F2 심사보고서 반영 위치 안내 ----------

MSG_REFLECT_FAILED = "제안을 만들지 못했습니다. 잠시 후 다시 시도해 주세요"


@app.post("/api/reflect")
async def post_reflect(file: UploadFile, changes: str = Form(...)):
    """F2: F1 변경 건마다 심사보고서에서 반영할 곳과 제안 글을 찾는다."""
    try:
        data = await read_docx_upload(file)
        report = read_report_blocks(data)
        change_list = parse_changes(changes)
    except extract.ExtractError as error:
        return fail(error.message)
    try:
        results = await run_in_threadpool(ai.find_reflect_locations, report, change_list)
    except ai.AiError:
        return fail(MSG_REFLECT_FAILED, status=502)
    return ok({"results": results, "demo": ai.demo_mode()})


def read_report_blocks(data: bytes) -> list:
    try:
        return extract.read_report(data)
    except Exception as error:
        raise extract.ExtractError(extract.MSG_UNREADABLE) from error


def parse_changes(raw: str) -> list[dict]:
    """화면에서 보낸 F1 변경 목록 [{id, slide, title, old, new}]."""
    try:
        items = json.loads(raw)
        return [
            {"id": int(i["id"]), "slide": str(i["slide"]), "title": str(i["title"]),
             "old": str(i["old"]), "new": str(i["new"])}
            for i in items
        ]
    except (ValueError, KeyError, TypeError) as error:
        raise extract.ExtractError(MSG_REFLECT_FAILED) from error


@app.post("/api/docx/tracked")
async def post_tracked_docx(file: UploadFile, edits: str = Form(...)):
    """체크한 제안을 변경 내용 추적으로 넣은 새 워드를 돌려준다 (F2·F3 공통). 원본은 그대로."""
    try:
        data = await read_docx_upload(file)
        edit_list = parse_edits(edits)
        result, _ = docx_tracked.build_tracked_docx(data, edit_list)
    except extract.ExtractError as error:
        return fail(error.message)
    except Exception:
        return fail(MSG_DOWNLOAD_FAILED)
    return Response(result, media_type=DOCX_MEDIA, headers={
        "Content-Disposition": download_name(file.filename),
    })


def parse_edits(raw: str) -> list:
    """화면에서 보낸 JSON 수정 목록을 Edit 목록으로 바꾼다."""
    items = json.loads(raw)
    return [
        docx_tracked.Edit(int(i["paragraph"]), int(i["start"]), int(i["end"]), str(i["old"]), str(i["new"]))
        for i in items
    ]


def download_name(filename: str) -> str:
    """'원본이름_수정본.docx' (한글 파일명도 깨지지 않게)."""
    name = f"{Path(filename or '심사보고서').stem}_수정본.docx"
    return f"attachment; filename=\"tracked.docx\"; filename*=UTF-8''{quote(name)}"


# ---------- F5 심사보고서 초안 작성 ----------

MSG_DRAFT_FAILED = "초안을 만들지 못했습니다. 잠시 후 다시 시도해 주세요"
MSG_DRAFT_NO_TEXT_PDF = "글자를 읽을 수 없는 PDF입니다(스캔/이미지). PPT 파일로 올려 주세요"
# PRD에 없는 경우에 쓰는 문구
MSG_DRAFT_DOWNLOAD_FAILED = "초안 워드를 만들지 못했습니다. 다시 시도해 주세요."


@app.post("/api/draft")
async def post_draft(ppt_file: UploadFile, template_file: UploadFile):
    """F5: 영업팀 PPT 내용으로, 양식 워드의 목차를 따라 초안을 쓴다."""
    try:
        slides = await read_draft_slides(ppt_file)
        template = read_draft_template(await read_docx_upload(template_file))
    except (extract.ExtractError, draft.TemplateError) as error:
        return fail(error.message)
    try:
        result = await run_in_threadpool(ai.write_draft, slides, template, db.list_rules())
    except ai.AiError:
        return fail(MSG_DRAFT_FAILED, status=502)
    result["summary"] = draft.summarize(result["sections"])
    result["demo"] = ai.demo_mode()
    return ok(result)


async def read_draft_slides(upload: UploadFile) -> list:
    """PPT를 읽는다. 글자 없는 PDF 문구만 F5용으로 바꾼다."""
    try:
        return await read_slides(upload)
    except extract.ExtractError as error:
        if error.message == extract.MSG_NO_TEXT_PDF:
            raise extract.ExtractError(MSG_DRAFT_NO_TEXT_PDF) from error
        raise


def read_draft_template(data: bytes):
    try:
        return draft.read_template(data)
    except draft.TemplateError:
        raise
    except Exception as error:
        raise extract.ExtractError(extract.MSG_UNREADABLE) from error


@app.post("/api/draft/docx")
async def post_draft_docx(template_file: UploadFile, content: str = Form(...), ppt_name: str = Form("")):
    """초안을 양식 스타일로 쓴 새 워드를 돌려준다. 양식 파일은 그대로."""
    try:
        data = await read_docx_upload(template_file)
        result = draft.build_draft_docx(data, parse_draft(content))
    except extract.ExtractError as error:
        return fail(error.message)
    except Exception:
        return fail(MSG_DRAFT_DOWNLOAD_FAILED)
    return Response(result, media_type=DOCX_MEDIA, headers={
        "Content-Disposition": attachment(f"{Path(ppt_name or '영업팀').stem}_심사보고서_초안.docx"),
    })


def parse_draft(raw: str) -> dict:
    """화면에서 보낸 초안 {title, sections: [{heading, level, paragraphs: [{text}]}]}."""
    item = json.loads(raw)
    return {
        "title": str(item.get("title", "")),
        "sections": [
            {"heading": str(s["heading"]), "level": int(s["level"]),
             "paragraphs": [{"text": str(p["text"])} for p in s["paragraphs"]]}
            for s in item["sections"]
        ],
    }


def attachment(name: str) -> str:
    return f"attachment; filename=\"draft.docx\"; filename*=UTF-8''{quote(name)}"


# 정적 파일(화면)은 API 라우트 뒤에 둔다
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
