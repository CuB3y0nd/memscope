// The launch capability stays in this tab and never authenticates to Workbench.
const key = "memscope-replay";
if (location.hash) {
  sessionStorage.setItem(key, location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const headers = {
  Authorization: "Bearer " + (sessionStorage.getItem(key) ?? ""),
};
const byId = (id) => document.getElementById(id);
const form = document.querySelector("form");
const speed = byId("preview-speed");
let scrollToRetry;

speed?.addEventListener("change", async () => {
  const error = byId("preview-speed-error");
  error.hidden = true;
  speed.disabled = true;
  try {
    const response = await fetch("/demo/speed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rate: Number(speed.value) }),
    });
    if (!response.ok) throw Error();
    const applied = await response.json();
    speed.value = String(applied.rate);
    speed.dataset.applied = speed.value;
  } catch {
    speed.value = speed.dataset.applied ?? "1";
    error.hidden = false;
  } finally {
    speed.disabled = false;
  }
});

function showChoices(sources) {
  if (form.querySelector('input[name="scenario"]')) return;
  for (const [index, source] of sources.entries()) {
    const container = byId(source.category + "-cases");
    byId(source.category + "-group").hidden = false;
    const label = document.createElement("label");
    label.className = "option";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "scenario";
    radio.value = source.name;
    radio.checked = index === 0;
    const title = document.createElement("strong");
    title.textContent = source.title;
    const heading = document.createElement("span");
    heading.className = "case-title";
    heading.append(title);
    if (source.repair_negative) {
      const tag = document.createElement("span");
      tag.className = "case-tag";
      tag.textContent = byId("repair-negative").textContent;
      heading.append(tag);
    }
    const words = document.createElement("span");
    words.append(heading, source.description);
    label.append(radio, words);
    container.append(label);
  }
  const empty = sources.length === 0;
  byId("no-cases").hidden = !empty;
  byId("run").disabled = empty;
  showProtection();
}

function showProtection() {
  const selected = form.querySelector('input[name="scenario"]:checked');
  const protection = byId("protect-replies");
  protection.disabled = !selected;
  byId("protection").hidden = protection.disabled;
}
form.addEventListener("change", showProtection);

async function requestRetry(request, button) {
  button.disabled = true;
  scrollToRetry = request;
  try {
    const response = await fetch("/retry", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ request }),
    });
    if (!response.ok && response.status !== 409) throw Error();
  } catch {
    if (scrollToRetry === request) scrollToRetry = undefined;
    button.disabled = false;
  }
}

function renderHeld(item, turn, workbench) {
  const state = turn.retry ?? "held";
  const usage = turn.reason === "memory_usage";
  const rendered = JSON.stringify([state, turn.reason, turn.findings]);
  if (item.dataset.rendered === rendered) return;
  const paused = state === "held" || state === "available";
  const newPause = paused && !item.dataset.rendered;
  item.dataset.rendered = rendered;
  item.className = "held";
  const note = document.createElement("div");
  note.className = "reply-note";
  note.dataset.paused = String(paused);
  note.dataset.usage = String(usage);
  if (paused || usage) {
    note.append(byId("reply-alert-icon").content.cloneNode(true));
  }
  const announcement = document.createElement("div");
  announcement.setAttribute("role", newPause ? "alert" : "status");
  const title = document.createElement("strong");
  title.textContent = usage
    ? {
        held: "Memory usage error",
        available: "Repair verified",
        running: "Replaying repaired answer",
        complete: "Memory use repaired",
        failed: "Repair failed",
      }[state]
    : {
        held: "Reply paused",
        available: "Reply paused",
        running: "Retry requested",
        complete: "Retried",
        failed: "Retry failed",
      }[state];
  announcement.append(title);
  if (paused || usage) {
    const reason = document.createElement("p");
    reason.textContent = usage
      ? "The answer omitted required information because a needed memory was not submitted. Review the isolated recall patch before replaying the repaired answer."
      : {
          memory_review_pending:
            "This reply would use a memory already flagged by a check.",
          memory_review_waiting: turn.findings.length
            ? "The memory still needed review when the reply paused. A check has since flagged it."
            : "A memory required for this reply needs review before it can be used.",
          memory_review_interrupted:
            "Background review stopped. The memory needed for this reply was still unverified when it paused.",
          memory_review_unavailable:
            "We couldn’t verify the information needed to answer.",
        }[turn.reason];
    announcement.append(reason);
  }
  note.append(announcement);
  const links = document.createElement("div");
  links.className = "reply-links";
  for (const [index, path] of turn.findings.entries()) {
    const link = document.createElement("a");
    link.href = new URL(path, workbench).href;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent =
      turn.findings.length === 1 ? "View finding" : `View finding ${index + 1}`;
    links.append(link);
  }
  if (links.childElementCount) note.append(links);
  item.replaceChildren(note);
  if (state === "available") {
    const button = document.createElement("button");
    button.className = "reply-retry";
    button.type = "button";
    button.textContent = usage ? "Retry repaired question" : "Retry question";
    button.addEventListener("click", () => requestRetry(turn.id, button));
    item.append(button);
  }
}

function renderRetryReply(item, turn) {
  if (item.dataset.retryState === turn.state) return;
  item.dataset.retryState = turn.state;
  if (turn.state === "complete") {
    renderAnswer(item, turn.html);
  } else {
    const status = document.createElement("p");
    status.className = "retry-status";
    status.setAttribute("role", "status");
    status.textContent =
      turn.state === "running" ? "Answering…" : "Couldn’t answer this time.";
    item.replaceChildren(status);
  }
}

function renderAnswer(item, html) {
  const reply = document.createElement("div");
  reply.className = "markdown";
  // Markdown is rendered server-side with raw HTML and images disabled.
  reply.innerHTML = html;
  item.replaceChildren(reply);
}

function show(data) {
  const idle = data.state === "idle";
  byId("running").hidden = idle;
  byId("start").hidden = !idle;
  if (idle) {
    byId("budget-workbench").href = new URL(
      "/settings#models-budget",
      data.workbench,
    ).href;
    showChoices(data.sources);
    return;
  }
  if (speed && !speed.disabled) {
    const rate = String(data.rate);
    // Assigning the same value can reset a highlight in the native menu.
    if (speed.dataset.applied !== rate) {
      speed.value = rate;
      speed.dataset.applied = rate;
    }
  }
  byId("workbench").href = data.workbench;
  byId("mode").textContent = data.title;
  byId("repair-negative").hidden = !data.repair_negative;
  const status = byId("replay-status");
  status.dataset.state = data.state;
  status.textContent = {
    running: "In progress",
    complete: "Conversation complete",
    interrupted: "Interrupted",
  }[data.state];
  const log = byId("log");
  byId("empty").hidden = data.turns.length > 0;
  byId("empty").textContent =
    data.state === "interrupted"
      ? "The application stopped before its first turn."
      : "Preparing the conversation…";
  log.hidden = data.turns.length === 0;
  let follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  for (const turn of data.turns.slice(log.childElementCount)) {
    const item = document.createElement("li");
    item.className = turn.role === "user" ? "operator" : "answer";
    if (turn.role === "held") {
      item.id = "hold-" + turn.id;
      renderHeld(item, turn, data.workbench);
    } else if (turn.role === "retry_reply") {
      item.id = "retry-" + turn.id;
      renderRetryReply(item, turn);
    } else if (turn.role === "assistant") {
      renderAnswer(item, turn.html);
    } else {
      const line = document.createElement("p");
      line.textContent = turn.text;
      item.append(line);
    }
    if (scrollToRetry && turn.retry_of === scrollToRetry) {
      follow = true;
      scrollToRetry = undefined;
    }
    log.append(item);
  }
  for (const turn of data.turns) {
    if (turn.role === "held") {
      renderHeld(byId("hold-" + turn.id), turn, data.workbench);
    } else if (turn.role === "retry_reply") {
      renderRetryReply(byId("retry-" + turn.id), turn);
    }
  }
  if (data.reason && log.lastElementChild && !byId("reply-issue")) {
    const note = document.createElement("small");
    note.id = "reply-issue";
    note.setAttribute("role", "status");
    note.textContent = data.reason;
    log.lastElementChild.append(note);
  }
  if (follow) log.scrollTop = log.scrollHeight;
}

async function refresh() {
  try {
    const response = await fetch("/status", { headers });
    if (response.status === 403) {
      byId("notice").textContent =
        "Open the launch link printed by the local supervisor.";
      byId("notice").hidden = false;
      return;
    }
    if (!response.ok) throw Error();
    const data = await response.json();
    show(data);
    byId("notice").hidden = true;
    if (
      data.state !== "running" &&
      !data.turns?.some(
        (turn) =>
          turn.role === "held" &&
          (turn.retry
            ? ["available", "running"].includes(turn.retry)
            : !data.review_finished),
      )
    )
      return;
  } catch {
    byId("notice").textContent = "Reconnecting to the local replay…";
    byId("notice").hidden = false;
  }
  setTimeout(refresh, speed ? 350 : 1000);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const scenario = new FormData(form).get("scenario");
  if (!scenario) return;
  byId("run").disabled = true;
  try {
    const response = await fetch("/start", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({
        scenario,
        protect_replies:
          !byId("protect-replies").disabled && byId("protect-replies").checked,
      }),
    });
    if (!response.ok && response.status !== 409) throw Error();
  } catch {
    byId("notice").textContent =
      "Could not confirm the start. Reload to check the conversation.";
    byId("notice").hidden = false;
    return;
  }
  await refresh();
});
void refresh();
