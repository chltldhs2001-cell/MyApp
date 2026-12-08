# CLAUDE.md — 개발 원칙

## 작업 시작과 끝
- 개발을 다시 시작할 때는 항상 `current_status.md`를 먼저 읽고 시작한다.
- 작업을 마치거나 상태가 바뀔 때마다 `current_status.md`를 업데이트한다 (완료 · 진행 중 · 다음 할 것 · 미해결 이슈).
- 요구사항은 `PRD.md`를 기준으로 한다. PRD에 없는 기능은 만들지 않고, 필요하면 먼저 사용자에게 묻는다.

## 기술 스택
- 백엔드: Python 3.11+, FastAPI, Uvicorn
- 프론트: HTML + CSS + 순수 JavaScript (빌드 도구 없음), FastAPI가 정적 파일로 제공
- DB: SQLite (`data/app.db`), 표준 `sqlite3` 사용
- 파일 처리: python-pptx (PPT), pdfplumber (PDF), python-docx + lxml (워드, 변경 내용 추적은 `w:ins` / `w:del` 요소를 직접 작성)
- 비교: Python `difflib`
- AI: Anthropic Python SDK (Claude API), 키는 `.env`의 `ANTHROPIC_API_KEY`
- 설정: python-dotenv

## 폴더 구조
```
app/
  main.py          # FastAPI 앱, 라우트
  db.py            # SQLite 연결, 테이블 생성, 기본 규칙
  extract.py       # PPT/PDF/워드 텍스트 추출
  compare.py       # F1 비교
  style_check.py   # F3 자동 규칙
  ai.py            # F2, F3, F5 AI 호출 (AI 호출은 이 파일에서만)
  docx_tracked.py  # 변경 내용 추적 워드 생성
  draft.py         # F5 양식 읽기, 초안 워드 생성 (AI 없음)
  access.py        # 사용 코드 확인 (코드는 해시만 저장, ACCESS_CODE로 변경)
static/            # index.html, style.css, app.js
data/              # app.db (git 제외)
tests/             # 더미 자료와 테스트
```

## 코딩 규칙
- 함수는 짧게, 한 가지 일만 한다. 이름은 영어, 화면 문구와 주석은 한국어.
- 화면 문구는 PRD 5장에 적힌 문장을 그대로 쓴다.
- 서버 응답은 JSON: 성공 `{"ok": true, "data": ...}`, 실패 `{"ok": false, "message": "사용자에게 보여 줄 문구"}`.
- 모든 텍스트 파일은 BOM 없는 UTF-8로 저장한다. `.env`는 `encoding="utf-8-sig"`로 읽어 BOM을 무시한다.

## 가드레일
- 업로드한 원본 파일은 절대 수정하거나 덮어쓰지 않는다. 결과는 항상 새 파일로 만든다.
- AI는 "판단한다" 기능(F2, F3의 AI 규칙, F5 초안 작성)에서만 호출한다. 비교, 자동 규칙, 규칙 관리는 AI 없이 구현한다.
- 워드 수정은 본문 문단만 한다. 표 안 내용은 위치만 안내한다. (F5 초안 워드도 본문 문단만 쓴다)
- API 키를 코드나 로그에 쓰지 않는다. `.env`는 git에 올리지 않는다.
- 업로드 파일은 처리 후 임시 폴더에서 지운다. 파일 내용을 DB에 저장하지 않는다.
- 테스트에는 가짜(더미) 자료만 쓴다. 실제 딜 자료를 저장소에 넣지 않는다.
- 한 번에 한 개발 단계만 진행하고, 단계가 끝나면 사용자에게 확인받는다.
