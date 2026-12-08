// 심사보고서 도우미 화면 동작 (탭, 업로드 칸, F5 초안 작성, F1 변경점 비교, F2 반영 위치 안내, F3 문장 점검, F4 스타일 규칙 관리)

// 업로드 칸에 올린 파일 (칸 이름 → File)
const files = { draftPpt: null, draftTemplate: null, old: null, new: null, report: null, check: null };

const KIND_LABEL = { auto: "자동", ai: "AI" };

// ---------- 탭 ----------

function showTab(name) {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.classList.toggle("is-active", tab.dataset.tab === name);
    if (tab.dataset.tab === name) document.getElementById("hero-title").textContent = tab.textContent;
  });
  document.querySelectorAll(".screen").forEach((screen) => {
    screen.hidden = screen.id !== `screen-${name}`;
  });
  replayEntrance(document.getElementById("hero-title"));
}

// 탭을 바꿀 때 제목 등장 애니메이션을 다시 보여 준다
function replayEntrance(node) {
  node.classList.remove("is-entering");
  void node.offsetWidth;
  node.classList.add("is-entering");
}

function setupTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => showTab(tab.dataset.tab));
  });
}

// ---------- 사용 코드 ----------

const MSG_ACCESS_WRONG = "사용 코드가 맞지 않습니다";

// 모든 API 호출은 이 함수를 거친다. 사용 코드가 필요하다는 응답(401)이면 코드 화면을 띄운다.
async function apiFetch(url, options) {
  const response = await fetch(url, options);
  if (response.status === 401 && url !== "/api/access") showGate();
  return response;
}

function showGate() {
  document.getElementById("gate").hidden = false;
  document.body.classList.add("is-locked");
  document.getElementById("gate-code").focus();
}

function hideGate() {
  document.getElementById("gate").hidden = true;
  document.body.classList.remove("is-locked");
}

async function submitGate(event) {
  event.preventDefault();
  const input = document.getElementById("gate-code");
  const button = document.getElementById("btn-gate");
  hideError("gate-error");
  button.disabled = true;
  try {
    const response = await fetch("/api/access", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: input.value }),
    });
    const result = await response.json();
    if (!result.ok) throw new Error(result.message);
    hideGate();
    input.value = "";
    loadRules();
  } catch {
    showError("gate-error", MSG_ACCESS_WRONG);
    input.select();
  } finally {
    button.disabled = input.value.trim() === "";
  }
}

async function checkAccess() {
  try {
    const result = await fetch("/api/access").then((r) => r.json());
    if (result.ok && result.data.granted) {
      loadRules();
      return;
    }
  } catch {
    // 서버에 연결하지 못하면 코드 화면을 띄운다
  }
  showGate();
}

function setupGate() {
  const input = document.getElementById("gate-code");
  input.addEventListener("input", () => {
    document.getElementById("btn-gate").disabled = input.value.trim() === "";
  });
  document.getElementById("gate-form").addEventListener("submit", submitGate);
}

// ---------- 업로드 칸 ----------

function fileFormat(file) {
  return file.name.split(".").pop().toUpperCase();
}

// 칸마다 받을 수 있는 확장자와 틀렸을 때 문구 (PRD 5장)
const MSG_SLIDE_FORMAT = "PPT 또는 PDF 파일만 올릴 수 있습니다";
const MSG_WORD_FORMAT = "워드(.docx) 파일만 올릴 수 있습니다";

function isAccepted(zone, file) {
  const accept = zone.querySelector("input[type=file]").accept.split(",");
  return accept.includes("." + file.name.split(".").pop().toLowerCase());
}

function formatMessage(zone) {
  return zone.querySelector("input[type=file]").accept.includes(".docx") ? MSG_WORD_FORMAT : MSG_SLIDE_FORMAT;
}

function chooseFile(zone, file) {
  if (!isAccepted(zone, file)) {
    showError(zone.dataset.errorBox, formatMessage(zone));
    return;
  }
  hideError(zone.dataset.errorBox);
  setFile(zone, file);
}

function setFile(zone, file) {
  files[zone.dataset.slot] = file;
  zone.classList.add("is-filled");
  zone.querySelector(".dropzone-file").textContent = `${file.name} (${fileFormat(file)})`;
  updateButtons();
}

function setupDropzone(zone) {
  const input = zone.querySelector("input[type=file]");
  input.addEventListener("change", () => {
    if (input.files.length) chooseFile(zone, input.files[0]);
    input.value = "";  // 같은 파일을 다시 골라도 change가 일어나도록
  });
  zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    zone.classList.add("is-over");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("is-over"));
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("is-over");
    if (event.dataTransfer.files.length) chooseFile(zone, event.dataTransfer.files[0]);
  });
}

// ---------- 오류 띠 · 처리 중 ----------

function showError(boxId, message) {
  const box = document.getElementById(boxId);
  box.textContent = message;
  box.hidden = false;
}

function hideError(boxId) {
  document.getElementById(boxId).hidden = true;
}

function setBusy(buttonId, busyId, busy) {
  document.getElementById(buttonId).disabled = busy;
  document.getElementById(busyId).hidden = !busy;
  if (!busy) updateButtons();
}

async function postForm(url, formData) {
  const response = await apiFetch(url, { method: "POST", body: formData });
  return response.json();
}

// ---------- ⓪ 초안 작성 (F5) ----------

const MSG_DRAFT_DOWNLOAD_FAILED = "초안 워드를 만들지 못했습니다. 다시 시도해 주세요.";
const TODO_PATTERN = /\[확인 필요[^\]]*\]/g;

let draftData = null;       // 마지막 초안
let draftTemplate = null;   // 초안에 쓴 양식 워드 (내려받기에 다시 보냄)
let draftPptName = "";

async function runDraft() {
  hideError("draft-error");
  hideError("draft-ai-error");
  setBusy("btn-draft", "draft-busy", true);
  const form = new FormData();
  form.append("ppt_file", files.draftPpt);
  form.append("template_file", files.draftTemplate);
  const used = { ppt: files.draftPpt, template: files.draftTemplate };
  try {
    const response = await apiFetch("/api/draft", { method: "POST", body: form });
    const result = await response.json();
    if (result.ok) {
      draftTemplate = used.template;
      draftPptName = used.ppt.name;
      showDraft(result.data);
    } else if (response.status === 502) {
      document.getElementById("draft-ai-error").hidden = false;  // AI 실패: [다시 시도]
    } else {
      showError("draft-error", result.message);
    }
  } catch {
    document.getElementById("draft-ai-error").hidden = false;
  } finally {
    setBusy("btn-draft", "draft-busy", false);
  }
}

function showDraft(data) {
  draftData = data;
  document.getElementById("draft-empty").hidden = true;
  document.getElementById("draft-output").hidden = false;
  document.getElementById("draft-demo").hidden = !data.demo;
  document.getElementById("draft-summary").textContent =
    `목차 ${data.summary.sections}개 · 확인 필요 ${data.summary.todo}곳`;
  document.getElementById("draft-title").textContent = data.title;
  document.getElementById("draft-list").replaceChildren(...data.sections.map(draftSection));
}

function draftSection(section) {
  const block = el("div", "draft-section");
  const head = el("div", "draft-head");
  head.append(el("h3", `level-${Math.min(section.level, 3)}`, section.heading), copyButton(sectionText(section)));
  block.append(head);
  section.paragraphs.forEach((paragraph) => {
    block.append(todoParagraph(paragraph.text));
    if (paragraph.slides.length) {
      block.append(el("p", "draft-source", `근거: 슬라이드 ${paragraph.slides.join(", ")}`));
    }
  });
  return block;
}

// "[확인 필요: …]"는 노란 배경으로 강조
function todoParagraph(text) {
  const p = el("p");
  let pos = 0;
  for (const match of text.matchAll(TODO_PATTERN)) {
    p.append(document.createTextNode(text.slice(pos, match.index)), el("mark", "todo", match[0]));
    pos = match.index + match[0].length;
  }
  p.append(document.createTextNode(text.slice(pos)));
  return p;
}

function sectionText(section) {
  return [section.heading, ...section.paragraphs.map((p) => p.text)].join("\n");
}

async function downloadDraft() {
  if (!draftData || !draftTemplate) return;
  hideError("draft-error");
  const button = document.getElementById("btn-draft-download");
  const busy = document.getElementById("draft-download-busy");
  button.disabled = true;
  busy.hidden = false;
  const form = new FormData();
  form.append("template_file", draftTemplate);
  form.append("content", JSON.stringify(draftData));
  form.append("ppt_name", draftPptName);
  try {
    const response = await apiFetch("/api/draft/docx", { method: "POST", body: form });
    if (!response.ok) {
      const result = await response.json();
      showError("draft-error", result.message || MSG_DRAFT_DOWNLOAD_FAILED);
      return;
    }
    saveBlob(await response.blob(), downloadFileName(response, "심사보고서_초안.docx"));
  } catch {
    showError("draft-error", MSG_DRAFT_DOWNLOAD_FAILED);
  } finally {
    button.disabled = false;
    busy.hidden = true;
  }
}

function setupDraft() {
  document.getElementById("btn-draft").addEventListener("click", runDraft);
  document.getElementById("btn-draft-retry").addEventListener("click", runDraft);
  document.getElementById("btn-draft-download").addEventListener("click", downloadDraft);
}

// ---------- ① 변경점 비교 ----------

// PRD에 없는 경우(서버에 연결 못 함 등)에 쓰는 문구
const MSG_COMPARE_FAILED = "비교하지 못했습니다. 잠시 후 다시 시도해 주세요.";
const TYPE_LABEL = { number: "숫자", sentence: "문장" };

let compareFilter = "all";

async function runCompare() {
  hideError("compare-error");
  setBusy("btn-compare", "compare-busy", true);
  const form = new FormData();
  form.append("old_file", files.old);
  form.append("new_file", files.new);
  try {
    const result = await postForm("/api/compare", form);
    if (result.ok) showCompareResult(result.data);
    else showError("compare-error", result.message);
  } catch {
    showError("compare-error", MSG_COMPARE_FAILED);
  } finally {
    setBusy("btn-compare", "compare-busy", false);
  }
}

function showCompareResult(data) {
  document.getElementById("compare-empty").hidden = true;
  document.getElementById("compare-output").hidden = false;
  document.getElementById("pdf-warning").hidden = !data.has_pdf;
  document.getElementById("compare-summary").textContent = summaryText(data.summary);
  const nothing = data.slides.length === 0;
  document.getElementById("compare-nochange").hidden = !nothing;
  document.getElementById("compare-filters").hidden = nothing;
  document.getElementById("compare-list").replaceChildren(...data.slides.map(slideBlock));
  applyFilter();
  compareData = data;
  resetReflect();
  document.getElementById("reflect-area").hidden = nothing;  // 바뀐 내용이 있어야 반영할 것이 있다
}

function summaryText(s) {
  return `변경 ${s.total}건 · 숫자 ${s.number} · 문장 ${s.sentence} · ` +
    `추가 슬라이드 ${s.added_slides} · 삭제 슬라이드 ${s.deleted_slides}`;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function slideNumberText(slide) {
  if (slide.status === "added") return `슬라이드 ${slide.new_no}`;
  if (slide.status === "deleted") return `슬라이드 ${slide.old_no}`;
  if (slide.old_no === slide.new_no) return `슬라이드 ${slide.new_no}`;
  return `슬라이드 ${slide.old_no} → ${slide.new_no}`;
}

const STATUS_LABEL = { added: "추가된 슬라이드", deleted: "삭제된 슬라이드" };

function slideBlock(slide) {
  const block = el("div", "slide-block");
  block.dataset.status = slide.status;
  const head = el("div", "slide-head");
  head.append(el("span", "", slideNumberText(slide)), el("span", "", slide.title));
  if (STATUS_LABEL[slide.status]) head.append(el("span", "slide-status", STATUS_LABEL[slide.status]));
  block.append(head, slide.status === "changed" ? changeTable(slide.changes) : wholeSlideTable(slide));
  return block;
}

function tableWithHead() {
  const table = el("table", "diff-table");
  const head = el("tr");
  head.append(el("th", "col-type", "구분"), el("th", "", "이전"), el("th", "", "이후"));
  table.append(head);
  return table;
}

function changeTable(changes) {
  const table = tableWithHead();
  changes.forEach((change) => {
    const row = el("tr");
    row.dataset.type = change.type;
    row.append(el("td", "col-type", TYPE_LABEL[change.type]), segmentCell(change.old), segmentCell(change.new));
    table.append(row);
  });
  return table;
}

function wholeSlideTable(slide) {
  const table = tableWithHead();
  const kind = slide.status === "added" ? "ins" : "del";
  slide.lines.forEach((line) => {
    const row = el("tr");
    const filled = segmentCell([[kind, line]]);
    const empty = segmentCell([]);
    row.append(el("td", "col-type", ""), ...(kind === "ins" ? [empty, filled] : [filled, empty]));
    table.append(row);
  });
  return table;
}

function segmentCell(segments) {
  const td = el("td");
  if (segments.length === 0) {
    td.append(el("span", "diff-empty", "—"));
    return td;
  }
  segments.forEach(([kind, text]) => {
    if (kind === "same") td.append(document.createTextNode(text));
    else td.append(el(kind, "diff", text));
  });
  return td;
}

function applyFilter() {
  document.querySelectorAll(".filter").forEach((f) => f.classList.toggle("is-active", f.dataset.filter === compareFilter));
  document.querySelectorAll("#compare-list .slide-block").forEach((block) => {
    if (block.dataset.status !== "changed") {
      block.hidden = compareFilter !== "all";
      return;
    }
    let visible = 0;
    block.querySelectorAll("tr[data-type]").forEach((row) => {
      row.hidden = compareFilter !== "all" && row.dataset.type !== compareFilter;
      if (!row.hidden) visible += 1;
    });
    block.hidden = visible === 0;
  });
}

// ---------- ① 반영 영역 (F2) ----------

let compareData = null;   // 마지막 비교 결과
let reflectFile = null;   // 반영 위치 찾기에 쓴 심사보고서
let reflectChangeList = [];
let reflectResults = [];

// F1 결과를 변경 건 목록으로: 바뀐 줄 하나 = 1건, 추가/삭제 슬라이드 = 1건
function reflectChanges(data) {
  const list = [];
  data.slides.forEach((slide) => {
    const base = { slide: slideNumberText(slide), title: slide.title };
    if (slide.status === "changed") {
      slide.changes.forEach((c) => list.push({ ...base, id: list.length, old: c.old_text, new: c.new_text }));
    } else {
      const text = slide.lines.join(" / ");
      const old = slide.status === "deleted" ? text : "";
      const added = slide.status === "added" ? text : "";
      list.push({ ...base, id: list.length, old, new: added, status: slide.status });
    }
  });
  return list;
}

function resetReflect() {
  reflectResults = [];
  document.getElementById("reflect-output").hidden = true;
  document.getElementById("reflect-list").replaceChildren();
  hideError("reflect-error");
  hideError("reflect-ai-error");
}

async function runReflect() {
  hideError("reflect-error");
  hideError("reflect-ai-error");
  setBusy("btn-reflect", "reflect-busy", true);
  const changes = reflectChanges(compareData);
  const form = new FormData();
  form.append("file", files.report);
  form.append("changes", JSON.stringify(changes));
  const usedFile = files.report;
  try {
    const response = await apiFetch("/api/reflect", { method: "POST", body: form });
    const result = await response.json();
    if (result.ok) {
      reflectFile = usedFile;
      reflectChangeList = changes;
      document.getElementById("reflect-demo").hidden = !result.data.demo;
      showReflectResult(result.data.results);
    } else if (response.status === 502) {
      document.getElementById("reflect-ai-error").hidden = false;  // AI 실패: [다시 시도]
    } else {
      showError("reflect-error", result.message);
    }
  } catch {
    document.getElementById("reflect-ai-error").hidden = false;
  } finally {
    setBusy("btn-reflect", "reflect-busy", false);
  }
}

function showReflectResult(results) {
  reflectResults = results;
  document.getElementById("reflect-output").hidden = false;
  document.getElementById("reflect-list").replaceChildren(...results.map(reflectCard));
  updateReflectCount();
}

function changeSummary(change) {
  if (change.status === "added") return `추가된 슬라이드: ${change.new}`;
  if (change.status === "deleted") return `삭제된 슬라이드: ${change.old}`;
  return `${change.old || "(없음)"} → ${change.new || "(없음)"}`;
}

function reflectCard(result) {
  const change = reflectChangeList.find((c) => c.id === result.change_id);
  const card = el("div", "reflect-card");
  card.append(
    el("div", "issue-label", `변경 내용 · ${change.slide} ${change.title}`),
    el("div", "issue-text", changeSummary(change)),
  );
  if (result.location === "none") {
    card.append(el("div", "reflect-note", "해당 문단 없음"));
    return card;
  }
  if (result.location === "table") card.append(el("div", "reflect-table-note", "표 안 내용 — 직접 수정 필요"));
  card.append(
    el("div", "issue-label", result.location === "table" ? "해당 칸 원문" : "해당 문단 원문"),
    el("div", "issue-text", result.original),
    el("div", "issue-label", "제안 문장"),
    el("div", "issue-text", result.suggestion),
  );
  card.append(result.location === "body" ? reflectActions(result) : copyOnly(result.suggestion));
  return card;
}

function reflectActions(result) {
  const actions = el("div", "issue-actions");
  const label = el("label");
  const box = el("input");
  box.type = "checkbox";
  box.checked = true;  // 기본 선택
  box.className = "reflect-check";
  box.dataset.change = result.change_id;
  box.addEventListener("change", updateReflectCount);
  label.append(box, document.createTextNode("반영"));
  actions.append(label, copyButton(result.suggestion));
  return actions;
}

function copyOnly(text) {
  const actions = el("div", "issue-actions");
  actions.append(el("span"), copyButton(text));
  return actions;
}

function selectedReflects() {
  const ids = [...document.querySelectorAll(".reflect-check:checked")].map((b) => Number(b.dataset.change));
  return reflectResults.filter((r) => r.location === "body" && ids.includes(r.change_id));
}

function updateReflectCount() {
  const count = selectedReflects().length;
  document.getElementById("reflect-selected").textContent = count;
  document.getElementById("btn-reflect-download").disabled = count === 0;
}

function reflectEdits(results) {
  return results.map((r) => ({ paragraph: r.paragraph, start: 0, end: r.original.length, old: r.original, new: r.suggestion }));
}

function setupReflect() {
  document.getElementById("btn-reflect").addEventListener("click", runReflect);
  document.getElementById("btn-reflect-retry").addEventListener("click", runReflect);
  document.getElementById("btn-reflect-download").addEventListener("click", () => {
    if (!reflectFile) return;
    downloadTracked(reflectFile, reflectEdits(selectedReflects()), "btn-reflect-download", "reflect-download-busy", "reflect-error");
  });
}

function setupCompare() {
  document.getElementById("btn-compare").addEventListener("click", runCompare);
  document.querySelectorAll(".filter").forEach((f) => {
    f.addEventListener("click", () => {
      compareFilter = f.dataset.filter;
      applyFilter();
    });
  });
}

// ---------- 버튼 활성화 ----------

function currentInputMode() {
  return document.querySelector(".subtab.is-active").dataset.input;
}

function hasCheckInput() {
  if (currentInputMode() === "upload") return files.check !== null;
  return document.getElementById("paste-text").value.trim() !== "";
}

function updateButtons() {
  document.getElementById("btn-draft").disabled = !(files.draftPpt && files.draftTemplate);
  document.getElementById("btn-compare").disabled = !(files.old && files.new);
  document.getElementById("btn-reflect").disabled = !files.report;
  document.getElementById("btn-check").disabled = !hasCheckInput();
}

// ---------- ② 문장 점검 입력 탭 ----------

function setupSubtabs() {
  document.querySelectorAll(".subtab").forEach((subtab) => {
    subtab.addEventListener("click", () => {
      document.querySelectorAll(".subtab").forEach((s) => s.classList.toggle("is-active", s === subtab));
      document.getElementById("input-upload").hidden = subtab.dataset.input !== "upload";
      document.getElementById("input-paste").hidden = subtab.dataset.input !== "paste";
      updateButtons();
    });
  });
  document.getElementById("paste-text").addEventListener("input", updateButtons);
  document.getElementById("rules-link").addEventListener("click", (event) => {
    event.preventDefault();
    showTab("rules");
  });
}

// ---------- ② 문장 점검 ----------

// PRD에 없는 경우에 쓰는 문구
const MSG_CHECK_FAILED = "점검하지 못했습니다. 잠시 후 다시 시도해 주세요.";
const MSG_DOWNLOAD_FAILED = "수정본을 만들지 못했습니다. 다시 시도해 주세요.";

let checkedFile = null;   // 점검에 쓴 워드 파일 (내려받기에 다시 보냄)
let checkIssues = [];

function checkForm() {
  const form = new FormData();
  if (currentInputMode() === "upload") form.append("file", files.check);
  else form.append("text", document.getElementById("paste-text").value);
  return form;
}

async function runCheck() {
  hideError("check-error");
  setBusy("btn-check", "check-busy", true);
  const usedFile = currentInputMode() === "upload" ? files.check : null;
  try {
    const result = await postForm("/api/check", checkForm());
    if (result.ok) {
      checkedFile = usedFile;
      showCheckResult(result.data);
    } else {
      showError("check-error", result.message);
    }
  } catch {
    showError("check-error", MSG_CHECK_FAILED);
  } finally {
    setBusy("btn-check", "check-busy", false);
  }
}

function showCheckResult(data) {
  checkIssues = data.issues;
  document.getElementById("check-empty").hidden = true;
  document.getElementById("check-output").hidden = false;
  document.getElementById("ai-error").hidden = data.ai_ok;
  document.getElementById("check-demo").hidden = !data.demo;
  const s = data.summary;
  document.getElementById("check-summary").textContent = `지적 ${s.total}건 (자동 ${s.auto} · AI ${s.ai})`;
  document.getElementById("check-noissue").hidden = s.total > 0;
  document.getElementById("check-body").replaceChildren(...data.paragraphs.map(bodyParagraph));
  document.getElementById("issue-list").replaceChildren(...issueGroups(data.issues));
  document.getElementById("check-download-bar").hidden = data.source !== "docx";
  updateSelectedCount();
}

// 본문: 지적된 문장은 노란 배경, 누르면 오른쪽 지적으로 이동
function bodyParagraph(paragraph) {
  const p = el("p");
  const flagged = new Set(checkIssues.filter((i) => i.paragraph === paragraph.index).map((i) => i.sentence_id));
  let pos = 0;
  paragraph.sentences.forEach((sentence) => {
    if (!flagged.has(sentence.id)) return;
    p.append(document.createTextNode(paragraph.text.slice(pos, sentence.start)));
    const mark = el("mark", "", paragraph.text.slice(sentence.start, sentence.end));
    mark.addEventListener("click", () => jumpToIssue(sentence.id));
    p.append(mark);
    pos = sentence.end;
  });
  p.append(document.createTextNode(paragraph.text.slice(pos)));
  return p;
}

function jumpToIssue(sentenceId) {
  const card = document.querySelector(`.issue-card[data-sentence="${sentenceId}"]`);
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.add("is-flash");
  setTimeout(() => card.classList.remove("is-flash"), 1200);
}

// 오른쪽: 규칙별로 묶은 지적 카드
function issueGroups(issues) {
  const groups = new Map();
  issues.forEach((issue) => {
    if (!groups.has(issue.rule_id)) groups.set(issue.rule_id, []);
    groups.get(issue.rule_id).push(issue);
  });
  return [...groups.values()].map((list) => {
    const group = el("div", "issue-group");
    group.append(el("h4", "", `${list[0].rule_name} (${list.length})`), ...list.map(issueCard));
    return group;
  });
}

function issueCard(issue) {
  const card = el("div", "issue-card");
  card.dataset.sentence = issue.sentence_id;
  card.append(el("div", "issue-label", "원문"), el("div", "issue-text", issue.original));
  card.append(el("div", "issue-label", "제안 문장"));
  if (issue.suggestion === null) {
    card.append(el("div", "issue-text issue-manual", "직접 수정"));
    return card;
  }
  card.append(el("div", "issue-text", issue.suggestion), suggestionActions(issue));
  return card;
}

function suggestionActions(issue) {
  const actions = el("div", "issue-actions");
  const label = el("label");
  const box = el("input");
  box.type = "checkbox";
  box.checked = true;  // 기본 선택
  box.className = "issue-check";
  box.dataset.issue = issue.id;
  box.addEventListener("change", updateSelectedCount);
  label.append(box, document.createTextNode("반영"));
  actions.append(label, copyButton(issue.suggestion));
  return actions;
}

function copyButton(text) {
  const button = el("button", "btn btn-small", "복사");
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text);
    button.textContent = "복사됨";
    setTimeout(() => (button.textContent = "복사"), 1000);
  });
  return button;
}

function selectedIssues() {
  const ids = [...document.querySelectorAll("#issue-list .issue-check:checked")].map((b) => Number(b.dataset.issue));
  return checkIssues.filter((issue) => ids.includes(issue.id));
}

function updateSelectedCount() {
  const count = selectedIssues().length;
  document.getElementById("check-selected").textContent = count;
  document.getElementById("btn-check-download").disabled = count === 0;
}

// 수정본 워드 내려받기 (F2와 같은 API)
function issueEdits(issues) {
  return issues.map((i) => ({ paragraph: i.paragraph, start: i.start, end: i.end, old: i.original, new: i.suggestion }));
}

async function downloadTracked(file, edits, buttonId, busyId, errorBoxId) {
  hideError(errorBoxId);
  document.getElementById(buttonId).disabled = true;
  document.getElementById(busyId).hidden = false;
  const form = new FormData();
  form.append("file", file);
  form.append("edits", JSON.stringify(edits));
  try {
    const response = await apiFetch("/api/docx/tracked", { method: "POST", body: form });
    if (!response.ok) {
      const result = await response.json();
      showError(errorBoxId, result.message || MSG_DOWNLOAD_FAILED);
      return;
    }
    saveBlob(await response.blob(), downloadFileName(response, file.name));
  } catch {
    showError(errorBoxId, MSG_DOWNLOAD_FAILED);
  } finally {
    document.getElementById(buttonId).disabled = false;
    document.getElementById(busyId).hidden = true;
  }
}

function downloadFileName(response, original) {
  const header = response.headers.get("Content-Disposition") || "";
  const match = header.match(/filename\*=UTF-8''([^;]+)/);
  return match ? decodeURIComponent(match[1]) : original.replace(/\.docx$/i, "") + "_수정본.docx";
}

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = el("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function setupCheck() {
  document.getElementById("btn-check").addEventListener("click", runCheck);
  document.getElementById("btn-ai-retry").addEventListener("click", runCheck);
  document.getElementById("btn-check-download").addEventListener("click", () => {
    if (!checkedFile) return;
    downloadTracked(checkedFile, issueEdits(selectedIssues()), "btn-check-download", "download-busy", "check-error");
  });
}

// ---------- ③ 스타일 규칙 ----------

function cell(text) {
  const td = document.createElement("td");
  td.textContent = text;
  return td;
}

const MSG_SAVE_FAILED = "저장하지 못했습니다. 다시 시도해 주세요.";

let rulesCache = [];
let editingRule = null;   // 수정 중인 규칙 (추가면 null)
let deletingRuleId = null;

async function requestJson(method, url, body) {
  const options = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) options.body = JSON.stringify(body);
  try {
    const response = await apiFetch(url, options);
    return await response.json();
  } catch {
    return { ok: false, message: MSG_SAVE_FAILED };
  }
}

// 기준값을 쓰는 규칙: 자동 규칙 중 기준값이 있는 것 (예: 문장 길이)
function needsThreshold(rule) {
  return rule !== null && rule.kind === "auto" && rule.threshold !== null;
}

function switchCell(rule) {
  const td = document.createElement("td");
  td.innerHTML = '<label class="switch"><input type="checkbox"><span></span></label>';
  const input = td.querySelector("input");
  input.checked = rule.enabled;
  input.setAttribute("aria-label", `${rule.name} 사용`);
  input.addEventListener("change", () => toggleRule(rule, input));
  return td;
}

function actionButton(label, onClick) {
  const button = el("button", "btn btn-small", label);
  button.addEventListener("click", onClick);
  return button;
}

function actionsCell(rule) {
  const td = el("td", "actions");
  const remove = actionButton("삭제", () => openDeleteDialog(rule));
  // 자동 규칙(기본 2개)은 다시 만들 수 없어 삭제를 막는다. 끄기는 가능
  if (rule.kind === "auto") {
    remove.disabled = true;
    remove.title = "자동 규칙은 삭제할 수 없습니다. 사용 스위치로 끌 수 있습니다.";
  }
  td.append(actionButton("수정", () => openRuleDialog(rule)), document.createTextNode(" "), remove);
  return td;
}

function ruleRow(rule) {
  const tr = document.createElement("tr");
  tr.append(
    switchCell(rule),
    cell(rule.name),
    cell(KIND_LABEL[rule.kind]),
    cell(rule.description),
    cell(rule.threshold ?? "-"),
    actionsCell(rule),
  );
  return tr;
}

function renderRules(rules) {
  rulesCache = rules;
  const body = document.getElementById("rules-body");
  body.replaceChildren(...rules.map(ruleRow));
  document.getElementById("rules-empty").hidden = rules.length > 0;
  document.querySelector(".rules-table").hidden = rules.length === 0;
  document.getElementById("enabled-count").textContent = rules.filter((r) => r.enabled).length;
}

async function loadRules() {
  const result = await requestJson("GET", "/api/rules");
  if (result.ok) renderRules(result.data);
}

// 켜기/끄기
async function toggleRule(rule, input) {
  hideError("rules-error");
  input.disabled = true;
  const result = await requestJson("PATCH", `/api/rules/${rule.id}/enabled`, { enabled: input.checked });
  input.disabled = false;
  if (!result.ok) {
    input.checked = !input.checked;  // 원래대로 되돌린다
    showError("rules-error", result.message);
    return;
  }
  await loadRules();
}

// [규칙 추가]·[수정] 입력창
function openRuleDialog(rule) {
  editingRule = rule;
  hideError("rules-error");
  hideError("rule-dialog-error");
  document.getElementById("rule-dialog-title").textContent = rule ? "규칙 수정" : "규칙 추가";
  document.getElementById("rule-name").value = rule ? rule.name : "";
  document.getElementById("rule-description").value = rule ? rule.description : "";
  document.getElementById("rule-threshold").value = needsThreshold(rule) ? rule.threshold : "";
  document.getElementById("rule-threshold-field").hidden = !needsThreshold(rule);
  document.getElementById("rule-password").value = "";
  document.getElementById("rule-password-field").hidden = !rule;  // 수정할 때만 비밀번호
  updateRuleSaveButton();
  document.getElementById("rule-dialog").showModal();
}

function ruleFormValues() {
  return {
    name: document.getElementById("rule-name").value.trim(),
    description: document.getElementById("rule-description").value.trim(),
    threshold: parseInt(document.getElementById("rule-threshold").value, 10),
    password: document.getElementById("rule-password").value,
  };
}

function updateRuleSaveButton() {
  const { name, description, threshold, password } = ruleFormValues();
  const thresholdOk = !needsThreshold(editingRule) || threshold >= 1;
  const passwordOk = !editingRule || password.trim() !== "";
  document.getElementById("btn-rule-save").disabled = !(name && description && thresholdOk && passwordOk);
}

async function saveRule(event) {
  event.preventDefault();
  const values = ruleFormValues();
  const body = { name: values.name, description: values.description };
  if (needsThreshold(editingRule)) body.threshold = values.threshold;
  if (editingRule) body.password = values.password;
  const save = document.getElementById("btn-rule-save");
  save.disabled = true;
  const result = editingRule
    ? await requestJson("PUT", `/api/rules/${editingRule.id}`, body)
    : await requestJson("POST", "/api/rules", body);
  updateRuleSaveButton();
  if (!result.ok) {
    showError("rule-dialog-error", result.message);
    if (result.message === MSG_DELETE_PASSWORD_WRONG) document.getElementById("rule-password").select();
    return;
  }
  document.getElementById("rule-dialog").close();
  await loadRules();
}

// [삭제] 확인: 비밀번호가 맞아야 지운다
const MSG_DELETE_PASSWORD_WRONG = "비밀번호가 맞지 않습니다";

function openDeleteDialog(rule) {
  deletingRuleId = rule.id;
  hideError("rules-error");
  hideError("delete-error");
  const input = document.getElementById("delete-password");
  input.value = "";
  document.getElementById("btn-delete-confirm").disabled = true;
  document.getElementById("delete-dialog").showModal();
  input.focus();
}

async function confirmDelete(event) {
  event.preventDefault();
  const input = document.getElementById("delete-password");
  const button = document.getElementById("btn-delete-confirm");
  button.disabled = true;
  const result = await requestJson("DELETE", `/api/rules/${deletingRuleId}`, { password: input.value });
  button.disabled = false;
  if (!result.ok && result.message === MSG_DELETE_PASSWORD_WRONG) {
    showError("delete-error", result.message);  // 창은 열어 두고 다시 입력
    input.select();
    return;
  }
  document.getElementById("delete-dialog").close();
  if (!result.ok) showError("rules-error", result.message);
  await loadRules();
}

function setupRules() {
  document.getElementById("btn-add-rule").addEventListener("click", () => openRuleDialog(null));
  document.getElementById("rule-form").addEventListener("submit", saveRule);
  ["rule-name", "rule-description", "rule-threshold", "rule-password"].forEach((id) => {
    document.getElementById(id).addEventListener("input", updateRuleSaveButton);
  });
  document.getElementById("btn-rule-cancel").addEventListener("click", () => document.getElementById("rule-dialog").close());
  document.getElementById("delete-form").addEventListener("submit", confirmDelete);
  document.getElementById("delete-password").addEventListener("input", (event) => {
    document.getElementById("btn-delete-confirm").disabled = event.target.value.trim() === "";
  });
  document.getElementById("btn-delete-cancel").addEventListener("click", () => document.getElementById("delete-dialog").close());
}

// ---------- 시작 ----------

setupTabs();
setupDraft();
setupSubtabs();
setupCompare();
setupReflect();
setupCheck();
setupRules();
document.querySelectorAll(".dropzone").forEach(setupDropzone);
setupGate();
checkAccess();  // 코드를 확인했으면 규칙을 불러오고, 아니면 코드 화면
