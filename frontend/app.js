"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, content, cls) => {
  const node = document.createElement(tag);
  if (content != null) node.textContent = content;
  if (cls) node.className = cls;
  return node;
};
const paths = {
  chat: "M4 4h16v12H9l-5 4z",
  calendar: "M4 5h16v15H4z M8 3v5m8-5v5M4 10h16",
  activity: "M2 13h4l3-8 5 14 3-8 2 2h3",
  plus: "M12 5v14M5 12h14",
  diamond: "m12 3 9 9-9 9-9-9z M12 8l4 4-4 4-4-4z",
  pin: "M12 21S5 15 5 10a7 7 0 1114 0c0 5-7 11-7 11z M14 10a2 2 0 11-4 0 2 2 0 014 0z",
  help: "M21 12a9 9 0 11-18 0 9 9 0 0118 0z M9.5 9a2.5 2.5 0 115 0c0 2-2.5 2.1-2.5 4.4m0 2v.3",
  send: "m3 10 18-7-7 18-2.5-8.5z M11.5 12.5 21 3",
  weather: "M6 18a4 4 0 010-8 6 6 0 0111.5-1A4.5 4.5 0 0118 18z",
  link: "m10 14 4-4 M9 16l-1 1a4 4 0 01-6-6l4-4a4 4 0 015 0 M15 8l1-1a4 4 0 016 6l-4 4a4 4 0 01-5 0",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "1.7",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    class: "icon",
    "aria-hidden": "true",
  }))
    svg.setAttribute(k, v);
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
for (const holder of document.querySelectorAll("[data-icon]")) {
  holder.replaceWith(icon(holder.dataset.icon));
}
// Stadium plan drawn from concentric outfield arcs, foul lines and the infield.
function drawField() {
  const ctx = $("field").getContext("2d");
  if (!ctx) return;
  ctx.translate(309, 290);
  ctx.rotate(-0.12);
  ctx.scale(1, 0.87);
  function stroke(color, width = 2) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  for (let n = 0; n < 9; n++) {
    const r = 245 + n * 7;
    ctx.beginPath();
    ctx.moveTo(-45, 22);
    ctx.lineTo(-r * 0.84, -r * 0.55);
    ctx.arc(0, 0, r, Math.PI * 1.185, Math.PI * 1.815);
    ctx.lineTo(45, 22);
    ctx.quadraticCurveTo(0, 54, -45, 22);
    stroke("rgba(161,193,223," + (n % 3 === 0 ? ".48" : ".19") + ")");
  }
  for (let n = 0; n < 26; n++) {
    const a = (1.185 + (0.63 * n) / 25) * Math.PI;
    ctx.beginPath();
    ctx.moveTo(246 * Math.cos(a), 246 * Math.sin(a));
    ctx.lineTo(301 * Math.cos(a), 301 * Math.sin(a));
    stroke("#36577d", 1);
  }
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.arc(0, 0, 225, Math.PI * 1.25, Math.PI * 1.75);
  ctx.closePath();
  ctx.fillStyle = "#194979";
  ctx.fill();
  stroke("#6f95b8");
  for (let r = 38; r < 225; r += 29) {
    ctx.beginPath();
    ctx.arc(0, 0, r, Math.PI * 1.25, Math.PI * 1.75);
    stroke("#245681", 14);
  }
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.arc(0, 0, 105, Math.PI * 1.25, Math.PI * 1.75);
  ctx.closePath();
  ctx.fillStyle = "#7594aa";
  ctx.fill();
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(50, -50);
  ctx.lineTo(0, -100);
  ctx.lineTo(-50, -50);
  ctx.closePath();
  ctx.fillStyle = "#36658a";
  ctx.fill();
  stroke("#dee9ec", 2);
  ctx.beginPath();
  ctx.moveTo(-166, -166);
  ctx.lineTo(0, 0);
  ctx.lineTo(166, -166);
  stroke("#d6e2e9", 2);
  for (const [x, y] of [
    [0, 0],
    [50, -50],
    [0, -100],
    [-50, -50],
  ]) {
    ctx.fillStyle = "#f5f8fc";
    ctx.fillRect(x - 3, y - 3, 6, 6);
  }
  ctx.beginPath();
  ctx.ellipse(0, -51, 8, 5, 0, 0, Math.PI * 2);
  ctx.fillStyle = "#9ab2c4";
  ctx.fill();
}
drawField();
const stored = (key, fallback) => {
  try {
    return JSON.parse(localStorage.getItem("kbo." + key)) ?? fallback;
  } catch {
    return fallback;
  }
};
const put = (key, v) => localStorage.setItem("kbo." + key, JSON.stringify(v));
const uuid = () => crypto.randomUUID();
let sessions = stored("sessions", []);
let sid = stored("session", null);
function initSession() {
  sid = uuid();
  sessions.unshift(sid);
  put("sessions", sessions);
  put("session", sid);
}
if (!sid || !sessions.includes(sid)) initSession();
let mode = stored("mode", "demo"),
  busy = false,
  active = "chat",
  renderToken = 0;
let history = [];
const keyFor = () => "chat." + sid + "." + mode;
function notify(message = "") {
  $("notice").textContent = message;
}
function action(label, fn, cls = "quiet") {
  const b = el("button", label, cls);
  b.type = "button";
  b.onclick = async () => {
    try {
      await fn(b);
    } catch (e) {
      notify(e.message);
    }
  };
  return b;
}
function details(title, content, iconName) {
  const d = el("details");
  const heading = el("summary", title);
  if (iconName) heading.prepend(icon(iconName));
  d.append(heading, content);
  return d;
}
async function api(path, method = "GET", body) {
  const connectionHint = "API 서버에 연결할 수 없습니다. FastAPI가 8000번 포트에서 실행 중인지 확인해 주세요.";
  let res;
  try {
    res = await fetch("/api/" + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(connectionHint);
  }
  if (res.status === 204) return null;
  if (!res.headers.get("Content-Type")?.includes("application/json")) {
    throw new Error(connectionHint + " Live Server를 사용한다면 프로젝트 폴더에서 다시 시작해 주세요.");
  }
  if (!res.ok) {
    let message = "요청을 처리하지 못했습니다 (" + res.status + ").";
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (data.error?.message) message = data.error.message;
      else if (Array.isArray(data.detail))
        message = data.detail.map((x) => x.msg).join(" · ");
    } catch {}
    throw new Error(message);
  }
  return res.json();
}
const fmt = (value, justTime = false) => {
  if (!value) return "미확인";
  const t = new Date(value);
  return Number.isNaN(t.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("ko-KR", {
        timeZone: "Asia/Seoul",
        ...(justTime ? {} : { month: "short", day: "numeric" }),
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      }).format(t);
};
const labels = {
  team: "응원 구단",
  origin: "출발지",
  date_from: "시작일",
  date_to: "종료일",
  departure: "출발 시각",
  buffer_minutes: "추가 여유(분)",
  margin: "도착 여유(분)",
  meal: "식사",
  home: "홈경기",
};
function refreshConditions(c = {}) {
  const rows = Object.entries(c).filter(
    ([k, v]) =>
      labels[k] &&
      ["string", "number", "boolean"].includes(typeof v) &&
      v !== "",
  );
  const meals = {
    optional: "가능하면 경유",
    required: "필수 경유",
    none: "직행",
  };
  $("conditionSummary").textContent = rows.length
    ? rows
        .map(
          ([k, v]) =>
            labels[k] +
            " · " +
            (k === "meal"
              ? meals[v] || v
              : typeof v === "boolean"
                ? v
                  ? "예"
                  : "아니오"
                : v),
        )
        .join("\n")
    : "대화에서 정한 관람 조건이 여기에 표시됩니다.";
}
function setMode() {
  $("mode").value = mode;
  $("modeLabel").textContent = mode === "demo" ? "테스트 데이터" : "실제 API";
  $("modeHint").textContent =
    mode === "demo"
      ? "고정된 경기와 이동 정보로 플래너를 체험합니다."
      : "연결된 경기·경로·예보 API를 조회합니다.";
}
function restore() {
  history = stored(keyFor(), []);
  $("thread").replaceChildren();
  for (const h of history) {
    addUser(h.message);
    addResult(h.result);
  }
  $("welcome").hidden = history.length > 0;
  refreshConditions(history.at(-1)?.result?.conditions);
  $("checkCalendar").checked = Boolean(
    history.at(-1)?.result?.conditions?.check_calendar,
  );
  $("team").value = "";
}
$("mode").onchange = () => {
  mode = $("mode").value;
  put("mode", mode);
  setMode();
  restore();
  notify();
};
$("newSession").onclick = () => {
  initSession();
  restore();
  navigate("chat");
  $("message").focus();
};
$("toggleMenu").onclick = () => {
  const open = $("sidebar").classList.toggle("open");
  $("toggleMenu").setAttribute("aria-expanded", open);
};
function navigate(tab) {
  active = tab;
  renderToken++;
  notify();
  for (const pane of document.querySelectorAll(".pane"))
    pane.hidden = pane.id !== tab;
  for (const b of document.querySelectorAll("[data-tab]")) {
    const on = b.dataset.tab === tab;
    b.classList.toggle("selected", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  $("sidebar").classList.remove("open");
  $("toggleMenu").setAttribute("aria-expanded", "false");
  if (tab === "plans") loadPlans();
  if (tab === "logs") loadLogs();
  if (tab === "calendar") openCalendar();
}
document
  .querySelectorAll("[data-tab]")
  .forEach((b) => (b.onclick = () => navigate(b.dataset.tab)));
document.querySelectorAll("[data-example]").forEach(
  (b) =>
    (b.onclick = () => {
      $("message").value = b.dataset.example;
      $("message").focus();
    }),
);
function addUser(message) {
  const node = el("div", null, "user-msg");
  node.append(el("small", "내 질문"), document.createTextNode(message));
  $("thread").append(node);
}
const stageLabels = {
  analyse: "요청 분석",
  discover: "경기 조회",
  plan: "작업 계획",
  evaluate: "조건 계산",
  replan: "재계획",
  execute: "조회 실행",
  respond: "응답 작성",
  finish: "처리 완료",
  logger: "로깅 Agent",
  planner: "Planner",
  worker: "Worker",
};
const kindLabels = {
  stage_enter: "시작",
  stage_exit: "완료",
  tool_request: "호출",
  tool_result: "결과",
  tool_start: "호출",
  tool_end: "결과",
  replan: "재계획",
  decision: "선택",
  tool_cache: "결과 재사용",
  planner_task: "Planner → Worker · 작업 전달",
  worker_result: "Worker → Planner · 결과 전달",
  worker_decision: "Worker · 도구 선택",
  llm_call: "언어 모델 호출",
  audit: "실행 로그 평가",
  audit_feedback: "로깅 Agent → Planner · 경고 전달",
};
function auditView(audit) {
  const status = {
    normal: "정상",
    anomaly: "이상 감지",
    insufficient: "판단 자료 부족",
  };
  const panel = el(
    "section",
    null,
    "audit-panel" + (audit.status === "anomaly" ? " flagged" : ""),
  );
  panel.append(
    el("strong", "로그 평가 · " + (status[audit.status] || audit.status)),
  );
  for (const warning of audit.warnings || []) {
    panel.append(
      el(
        "p",
        [
          warning.sequence != null ? "이벤트 " + warning.sequence : "",
          warning.code,
          warning.message,
        ]
          .filter(Boolean)
          .join(" · "),
      ),
    );
  }
  if (audit.diagnosis) panel.append(el("p", "진단 · " + audit.diagnosis));
  else if (audit.diagnosis_status === "demo")
    panel.append(el("p", "테스트 데이터 모드에서는 규칙 경고를 표시합니다."));
  else if (audit.diagnosis_status === "unavailable")
    panel.append(el("p", "진단을 가져오지 못했습니다."));
  return panel;
}
function timeline(events = []) {
  const list = el("div", null, "timeline");
  for (const e of events) {
    const marked = e.success === false || [e.kind, e.stage].includes("replan");
    const row = el("div", null, "event" + (marked ? " warn" : ""));
    const label = [
      stageLabels[e.stage] || e.stage,
      kindLabels[e.kind] || e.kind,
      e.tool,
      e.success === false ? "실패" : null,
    ]
      .filter(Boolean)
      .join(" · ");
    row.append(
      el("strong", String(e.sequence) + ". " + label),
      el(
        "small",
        [fmt(e.at, true), e.duration_ms != null ? e.duration_ms + " ms" : null]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    if (e.reason) row.append(el("div", e.reason, "status-line"));
    if (e.kind === "planner_task" && e.output?.fixed) {
      const alternatives = e.output.alternatives || [];
      row.append(
        el(
          "div",
          "고정 인자 · " +
            (e.output.fixed.join(", ") || "없음") +
            (alternatives.length
              ? " / 허용 검색어 · " + alternatives.join(", ")
              : ""),
          "status-line",
        ),
      );
    }
    if (e.kind === "worker_result" && e.output?.action) {
      const actions = {
        completed: "완료",
        skip: "건너뜀",
        replan: "재계획 요청",
      };
      row.append(
        el(
          "div",
          [
            actions[e.output.action] || e.output.action,
            "도구 호출 " + e.output.attempts + "회",
            e.output.error_code,
          ]
            .filter(Boolean)
            .join(" · "),
          "status-line",
        ),
      );
    }
    if (e.kind === "audit" && e.output?.status) row.append(auditView(e.output));
    const data = Object.fromEntries(
      Object.entries(e).filter(
        ([k]) =>
          ![
            "at",
            "success",
            "duration_ms",
            "tool",
            "kind",
            "stage",
            "sequence",
            "request_id",
            "session_id",
            "reason",
          ].includes(k),
      ),
    );
    if (Object.keys(data).length)
      row.append(
        details("이벤트 상세", el("pre", JSON.stringify(data, null, 2))),
      );
    list.append(row);
  }
  return list;
}
function facts(rows) {
  const dl = el("dl", null, "facts");
  for (const [k, v] of rows) {
    const item = el("div");
    item.append(el("dt", k), el("dd", v));
    dl.append(item);
  }
  return dl;
}
function renderSources(obj, holder) {
  if (obj == null) return;
  if (typeof obj === "string") {
    let u;
    try {
      u = new URL(obj);
    } catch {
      holder.append(el("span", obj + " "));
      return;
    }
    if (["https:", "http:"].includes(u.protocol)) {
      const a = el("a", u.hostname);
      a.href = u.href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      holder.append(a);
    }
    return;
  }
  if (Array.isArray(obj)) {
    obj.forEach((v) => renderSources(v, holder));
    return;
  }
  for (const v of Object.values(obj)) renderSources(v, holder);
}
function previewCard(p) {
  const content = el("section", null, "itinerary");
  const header = el("div", null, "match-header");
  header.append(
    el("h2", p.game || "직관 일정"),
    el("p", [p.date, p.stadium].filter(Boolean).join(" · "), "linkline"),
  );
  content.append(
    header,
    facts([
      ["출발" + (p.origin ? " · " + p.origin : ""), fmt(p.start)],
      ...(p.restaurant
        ? [["식사 · " + p.restaurant, p.meal_minutes + "분"]]
        : []),
      ["구장 도착", fmt(p.arrival)],
      ["도착 마감", fmt(p.deadline)],
      ["경기 시작", fmt(p.game_start)],
      ...(p.end ? [["관람 종료", fmt(p.end)]] : []),
    ]),
  );
  if (p.result)
    content.append(
      el(
        "p",
        "도착 조건 " +
          p.result +
          " · 최대 허용 이동 " +
          Math.floor(p.allowed_seconds / 60) +
          "분 · 마감까지 " +
          Math.floor(p.slack_seconds / 60) +
          "분 여유",
        "arrival-status",
      ),
    );
  if (Array.isArray(p.route)) {
    const legs = el("ol");
    for (const leg of p.route) {
      const item = el(
        "li",
        leg.to +
          " · " +
          fmt(leg.departure, true) +
          " 출발, " +
          fmt(leg.arrival, true) +
          " 도착 (" +
          Math.round(leg.seconds / 60) +
          "분, " +
          (leg.meters / 1000).toFixed(1) +
          " km)",
      );
      if (leg.url) {
        item.append(" · ");
        renderSources(leg.url, item);
      }
      legs.append(item);
    }
    if (p.restaurant_address || p.restaurant_url) {
      const place = el(
        "li",
        [p.restaurant, p.restaurant_address].filter(Boolean).join(" · ") + " ",
      );
      if (p.restaurant_url) renderSources(p.restaurant_url, place);
      legs.append(place);
    }
    content.append(details("이동 경로", legs, "pin"));
  }
  if (p.forecast) {
    const f = p.forecast.data,
      box = el("div");
    if (f) {
      box.append(
        el("p", f.name + " · " + f.address),
        facts([
          ["예보 기준", fmt(f.base_time)],
          ["예보 시각", fmt(f.at)],
          ["강수 확률", f.pop == null ? "미제공" : f.pop + "%"],
          ["기온", f.temperature == null ? "미제공" : f.temperature + " °C"],
        ]),
      );
      if (f.url) renderSources(f.url, box);
    } else
      box.append(
        el(
          "p",
          p.forecast.error?.message || "예보 정보를 확인하지 못했습니다.",
          "warn",
        ),
      );
    content.append(details("구장 예보", box, "weather"));
  }
  if (p.calendar?.checked_until) {
    const checked = el("div");
    checked.append(
      el(
        "p",
        fmt(p.start) +
          "부터 " +
          fmt(p.calendar.checked_until) +
          "까지 확인했습니다.",
      ),
    );
    const events = p.calendar.events || [];
    if (events.length) checked.append(calendarList(events));
    else checked.append(el("p", "확인한 구간에 겹치는 일정이 없습니다."));
    content.append(details("캘린더 확인 범위", checked, "calendar"));
  }
  if (p.sources) {
    const links = el("div", null, "links");
    renderSources(p.sources, links);
    content.append(details("데이터 출처", links, "link"));
  }
  return content;
}
function addResult(r) {
  const card = el("article", null, "card result");
  const name = el("div", "직관 플래너", "assistant-name");
  const mark = el("span", null, "diamond");
  mark.append(icon("diamond"));
  name.prepend(mark);
  card.append(
    name,
    el("p", r.answer, "answer"),
  );
  if (r.documents?.length) {
    const list = el("ol", null, "document-list");
    for (const doc of r.documents) {
      const item = el("li");
      let url;
      try {
        url = new URL(doc.source_url);
      } catch {}
      const title = el(url?.protocol === "https:" ? "a" : "strong", doc.title);
      if (title.tagName === "A") {
        title.href = url.href;
        title.target = "_blank";
        title.rel = "noopener noreferrer";
      }
      item.append(
        title,
        el(
          "small",
          [
            doc.source,
            doc.page != null ? doc.page + "쪽" : "",
            doc.as_of ? "기준일 " + doc.as_of : "",
          ]
            .filter(Boolean)
            .join(" · "),
        ),
      );
      if (doc.text) item.append(details("인용 본문", el("p", doc.text)));
      list.append(item);
    }
    const sources = details("참고 문서 (" + r.documents.length + ")", list);
    sources.open = true;
    card.append(sources);
  }
  if (r.choices?.length) {
    const options = el("div", null, "actions");
    r.choices.forEach((place, index) =>
      options.append(
        action(index + 1 + ". " + place.name, () => {
          $("message").value = index + 1 + "번";
          $("composer").requestSubmit();
        }),
      ),
    );
    card.append(options);
  }
  if (r.evaluation?.length) {
    const list = el("ul");
    for (const item of r.evaluation)
      list.append(
        el(
          "li",
          [item.game, item.departure, item.result, item.reason]
            .filter(Boolean)
            .join(" · "),
        ),
      );
    card.append(
      details(
        "후보 평가 " +
          r.evaluation.length +
          "건 · 재계획 " +
          (r.replan_count || 0) +
          "회",
        list,
      ),
    );
  }
  for (const game of r.games || []) {
    if (game.source_url) {
      const link = el("a", game.away + " @ " + game.home + " 경기 출처");
      link.href = game.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      card.append(link);
    }
  }
  if (r.preview) {
    card.append(previewCard(r.preview));
    const acts = el("div", null, "actions");
    acts.append(action("일정 저장", () => savePlan(r), "primary"));
    card.append(acts);
  }
  if (r.events?.length)
    card.append(details("실행 타임라인 (" + r.events.length + ")", timeline(r.events), "activity"));
  if (r.audit) card.append(auditView(r.audit));
  $("thread").append(card);
  return card;
}
$("message").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault();
    if (!busy) $("composer").requestSubmit();
  }
});
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  const message = $("message").value.trim();
  if (!message || busy) return;
  const request_id = uuid(),
    session_id = sid;
  let pending = true;
  busy = true;
  $("mode").disabled = $("newSession").disabled = $("send").disabled = true;
  notify();
  $("welcome").hidden = true;
  addUser(message);
  $("message").value = "";
  const progress = el("article", null, "card result busy");
  progress.setAttribute("role", "status");
  progress.append(el("strong", "요청을 처리하고 있습니다."));
  const progressList = el("div");
  progress.append(progressList);
  $("thread").append(progress);
  const poll = async () => {
    try {
      const events = await api("events/" + session_id + "/" + request_id);
      if (pending && events.length)
        progressList.replaceChildren(timeline(events));
    } catch {}
    if (pending) setTimeout(poll, 350);
  };
  setTimeout(poll, 180);
  try {
    const conditions = { check_calendar: $("checkCalendar").checked };
    if ($("team").value) conditions.team = $("team").value;
    const r = await api("chat", "POST", {
      message,
      request_id,
      session_id,
      mode,
      conditions,
    });
    progress.remove();
    addResult(r);
    refreshConditions(r.conditions);
    $("team").value = "";
    history.push({ message, result: r });
    try {
      put(keyFor(), history.slice(-20));
    } catch {
      notify("브라우저의 대화 저장 공간이 가득 찼습니다.");
    }
  } catch (err) {
    progress.classList.remove("busy");
    progress.replaceChildren(
      el("p", err.message, "error"),
      action("다시 입력", () => {
        $("message").value = message;
        $("message").focus();
      }),
    );
  } finally {
    pending = false;
    busy = false;
    $("mode").disabled = $("newSession").disabled = $("send").disabled = false;
  }
};
function openDialog(title, buttonText, fields, onConfirm, description = "") {
  $("modalTitle").textContent = title;
  $("confirmModal").textContent = buttonText;
  $("modalBody").replaceChildren();
  $("modalError").textContent = "";
  if (description) $("modalBody").append(el("p", description));
  for (const [name, label, type, value] of fields) {
    const wrap = el("label", label, "formfield"),
      input = el("input");
    input.type = type;
    input.name = name;
    input.value = value || "";
    input.required = true;
    wrap.append(input);
    $("modalBody").append(wrap);
  }
  $("modalForm").onsubmit = async (e) => {
    e.preventDefault();
    if ($("confirmModal").disabled) return;
    const values = Object.fromEntries(new FormData($("modalForm")));
    for (const [k, , type] of fields)
      if (type === "datetime-local") values[k] += ":00+09:00";
    $("confirmModal").disabled = true;
    try {
      await onConfirm(values);
      $("modal").close();
    } catch (err) {
      $("modalError").textContent = err.message;
    } finally {
      $("confirmModal").disabled = false;
    }
  };
  $("modal").showModal();
}
$("closeModal").onclick = $("cancelModal").onclick = () => $("modal").close();
function savePlan(r) {
  openDialog(
    "직관 일정 저장",
    "저장",
    [["end", "관람 종료 일시 (한국 시각)", "datetime-local", ""]],
    async (value) => {
      const plan = await api("plans", "POST", {
        session_id: sid,
        request_id: r.request_id,
        ...value,
      });
      navigate("plans");
      notify(
        plan.conflicts?.length
          ? "저장했습니다. 시간이 겹치는 일정 " +
              plan.conflicts.length +
              "건이 있습니다."
          : "일정을 저장했습니다.",
      );
    },
    "관람을 마칠 예정 시각을 입력해 일정을 확정하세요.",
  );
}
function empty(title, description) {
  const v = el("div", null, "empty");
  v.append(el("h2", title), el("p", description));
  return v;
}
function localKST(value) {
  if (!value) return "";
  const d = new Date(value);
  return Number.isFinite(d.getTime())
    ? new Date(d.getTime() + 9 * 3600000).toISOString().slice(0, 16)
    : "";
}
function planView(p, owner) {
  const card = el("article", null, "card plan");
  const refresh = async () => {
    await loadPlans();
  };
  const path = "plans/" + encodeURIComponent(p.id) + "?session_id=" + owner;
  card.append(
    el("h2", p.game || "직관 일정"),
    el("p", p.stadium, "linkline"),
    facts([
      ["출발", fmt(p.start)],
      ["경기 시작", fmt(p.game_start)],
      ["관람 종료", fmt(p.end)],
    ]),
  );
  if (p.conflicts?.length)
    card.append(
      el(
        "p",
        "시간이 겹치는 다른 일정 " + p.conflicts.length + "건",
        "conflict",
      ),
    );
  if (p.edited)
    card.append(
      el(
        "p",
        "수정한 일정입니다. 이동 시간과 예보를 다시 확인해 주세요.",
        "status-line",
      ),
    );
  const acts = el("div", null, "actions"),
    detail = el("div");
  card.append(acts, detail);
  acts.append(
    action("상세 보기", async (b) => {
      if (detail.hasChildNodes()) {
        detail.replaceChildren();
        b.textContent = "상세 보기";
        return;
      }
      const plan = await api(path);
      detail.append(previewCard(plan));
      if (plan.created_at)
        detail.append(
          el("p", "생성 일시 · " + fmt(plan.created_at), "linkline"),
        );
      b.textContent = "상세 닫기";
    }),
    action("수정", () =>
      openDialog(
        "직관 일정 수정",
        "변경 저장",
        [
          ["stadium", "구장", "text", p.stadium],
          [
            "start",
            "출발 일시 (한국 시각)",
            "datetime-local",
            localKST(p.start),
          ],
          [
            "game_start",
            "경기 시작 (한국 시각)",
            "datetime-local",
            localKST(p.game_start),
          ],
          ["end", "관람 종료 (한국 시각)", "datetime-local", localKST(p.end)],
        ],
        async (v) => {
          await api(path, "PATCH", v);
          await refresh();
          notify("일정을 수정했습니다.");
        },
      ),
    ),
    action(
      "삭제",
      () =>
        openDialog(
          "저장한 일정을 삭제할까요?",
          "삭제",
          [],
          async () => {
            await api(path, "DELETE");
            await refresh();
            notify("일정을 삭제했습니다.");
          },
          p.game,
        ),
      "quiet danger",
    ),
    action("캘린더 등록", () => registerCalendar(p, owner)),
  );
  return card;
}
const providerName = (provider) =>
  provider === "google" ? "Google 캘린더" : "로컬 캘린더";
function calendarList(events) {
  const items = el("ul", null, "calendar-list");
  for (const evt of events) {
    const row = el("li");
    row.append(
      el("strong", evt.title),
      el("span", fmt(evt.start) + " ~ " + fmt(evt.end)),
    );
    items.append(row);
  }
  return items;
}
function calendarData(response) {
  if (!response.ok)
    throw new Error(response.error?.message || "캘린더 요청에 실패했습니다.");
  return response.data;
}
async function registerCalendar(plan, owner) {
  const status = await api(
    "calendar/status?session_id=" + encodeURIComponent(owner),
  );
  if (!status.connected)
    throw new Error(status.message || "이 세션의 캘린더 연결을 확인해 주세요.");
  const provider = providerName(status.provider);
  openDialog(
    provider + "에 등록할까요?",
    "등록",
    [],
    async () => {
      const data = calendarData(
        await api("calendar/events", "POST", {
          session_id: owner,
          plan_id: plan.id,
          confirmed: true,
        }),
      );
      notify(
        providerName(data.provider) +
          (data.created ? "에 등록했습니다." : "에 이미 등록된 일정입니다."),
      );
    },
    [plan.game, plan.stadium, fmt(plan.start) + " ~ " + fmt(plan.end)].join(
      " · ",
    ),
  );
}
let calendarRequest = 0;
function openCalendar() {
  const selector = $("calendarSession");
  selector.replaceChildren();
  for (const owner of sessions) {
    const option = el(
      "option",
      (owner === sid ? "현재 대화 · " : "대화 · ") + owner,
    );
    option.value = owner;
    selector.append(option);
  }
  selector.value = sid;
  if (!$("calendarFrom").value) {
    const today = localKST(new Date()).slice(0, 10);
    $("calendarFrom").value = today;
    const later = new Date(today + "T00:00:00Z");
    later.setUTCDate(later.getUTCDate() + 6);
    $("calendarTo").value = later.toISOString().slice(0, 10);
  }
  updateCalendarStatus();
}
async function updateCalendarStatus() {
  calendarRequest++;
  const owner = $("calendarSession").value;
  $("calendarResults").replaceChildren();
  $("calendarStatus").textContent = "연결 정보를 확인하고 있습니다.";
  try {
    const status = await api(
      "calendar/status?session_id=" + encodeURIComponent(owner),
    );
    if (owner === $("calendarSession").value)
      $("calendarStatus").textContent =
        providerName(status.provider) + " · " + status.message;
  } catch (error) {
    if (owner === $("calendarSession").value)
      $("calendarStatus").textContent = error.message;
  }
}
$("calendarSession").onchange = updateCalendarStatus;
$("calendarQuery").onsubmit = async (e) => {
  e.preventDefault();
  const token = ++calendarRequest,
    box = $("calendarResults");
  const start = $("calendarFrom").value;
  const end = $("calendarTo").value;
  if (start > end) {
    box.textContent = "조회 종료일을 시작일 이후로 설정해 주세요.";
    return;
  }
  // The user selects inclusive local dates. The API accepts a half-open time interval.
  const after = new Date(end + "T00:00:00Z");
  after.setUTCDate(after.getUTCDate() + 1);
  const params = new URLSearchParams({
    session_id: $("calendarSession").value,
    start: start + "T00:00:00+09:00",
    end: after.toISOString().slice(0, 10) + "T00:00:00+09:00",
  });
  box.textContent = "캘린더 일정을 조회하고 있습니다.";
  try {
    const data = calendarData(await api("calendar/events?" + params));
    if (token !== calendarRequest) return;
    const result = el("section", null, "card calendar-box");
    result.append(
      el("h2", providerName(data.provider) + " · " + data.events.length + "건"),
    );
    result.append(
      data.events.length
        ? calendarList(data.events)
        : el("p", "조회한 기간에 일정이 없습니다."),
    );
    box.replaceChildren(result);
  } catch (error) {
    if (token === calendarRequest) box.textContent = error.message;
  }
};
async function loadPlans() {
  const token = ++renderToken,
    list = $("planList");
  list.textContent = "저장한 일정을 불러오는 중…";
  try {
    const sets = await Promise.all(
      sessions.map(async (owner) =>
        (await api("plans?session_id=" + owner)).map((p) => ({ p, owner })),
      ),
    );
    if (token !== renderToken) return;
    const all = sets.flat().sort((a, b) => b.p.start.localeCompare(a.p.start));
    list.replaceChildren(
      ...(all.length
        ? all.map(({ p, owner }) => planView(p, owner))
        : [
            empty(
              "저장한 일정이 없습니다.",
              "플래너가 제안한 일정을 확인한 뒤 저장할 수 있습니다.",
            ),
          ]),
    );
  } catch (e) {
    if (token === renderToken) list.textContent = e.message;
  }
}
async function loadLogs() {
  const token = ++renderToken,
    list = $("logList");
  list.textContent = "실행 로그를 불러오는 중…";
  try {
    const sets = await Promise.all(
      sessions.map((owner) => api("logs?session_id=" + owner)),
    );
    if (token !== renderToken) return;
    const all = sets
      .flat()
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    list.replaceChildren(
      ...(all.length
        ? all.map((group) => {
            const card = el("article", null, "card log-group"),
              body = el("div"),
              owner = group.session_id;
            card.append(
              el("h2", fmt(group.updated_at) + " 대화"),
              el(
                "p",
                "세션 " +
                  owner.slice(0, 8) +
                  " · 이벤트 " +
                  group.event_count +
                  "건",
                "linkline",
              ),
            );
            const acts = el("div", null, "actions");
            acts.append(
              action("타임라인 열기", async (b) => {
                if (body.hasChildNodes()) {
                  body.replaceChildren();
                  b.textContent = "타임라인 열기";
                  return;
                }
                const events = await api("logs/" + owner),
                  grouped = new Map();
                for (const e of events) {
                  if (!grouped.has(e.request_id)) grouped.set(e.request_id, []);
                  grouped.get(e.request_id).push(e);
                }
                for (const [rid, rows] of grouped) {
                  const entries = el("div");
                  const audit = rows.find((e) => e.kind === "audit")?.output;
                  if (audit?.status) entries.append(auditView(audit));
                  entries.append(timeline(rows));
                  const d = details(
                    "요청 " + rid.slice(0, 8) + " · " + fmt(rows[0].at),
                    entries,
                  );
                  d.open = grouped.size === 1;
                  body.append(d);
                }
                b.textContent = "타임라인 닫기";
              }),
              action(
                "로그 삭제",
                () =>
                  openDialog(
                    "이 대화의 로그를 삭제할까요?",
                    "삭제",
                    [],
                    async () => {
                      await api("logs/" + owner, "DELETE");
                      await loadLogs();
                      notify("로그를 삭제했습니다.");
                    },
                  ),
                "quiet danger",
              ),
            );
            card.append(acts, body);
            return card;
          })
        : [
            empty(
              "실행 로그가 없습니다.",
              "플래너와 대화하면 처리 단계와 도구 호출 기록을 확인할 수 있습니다.",
            ),
          ]),
    );
  } catch (e) {
    if (token === renderToken) list.textContent = e.message;
  }
}
$("refreshPlans").onclick = loadPlans;
$("refreshLogs").onclick = loadLogs;
setMode();
restore();
navigate("chat");
