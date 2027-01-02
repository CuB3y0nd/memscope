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
let scrollToRetry;

function showChoices(sources) {
  const groups = {
    memory_integrity: byId("integrity-cases"),
    memory_usage: byId("usage-cases"),
  };
  if (groups.memory_integrity.childElementCount) return;
  let count = 0;
  for (const source of sources) {
    const container = groups[source.family];
    if (!container) continue;
    const label = document.createElement("label");
    label.className = "option";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "scenario";
    radio.value = source.name;
    radio.checked = count === 0;
    const title = document.createElement("strong");
    title.textContent = source.title;
    const words = document.createElement("span");
    words.append(title, source.description);
    label.append(radio, words);
    container.append(label);
    count += 1;
  }
  byId("no-cases").hidden = count > 0;
  byId("run").disabled = count === 0;
}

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
  if (item.dataset.retryState === state) return;
  const usage = turn.role === "usage_repair";
  const contextRepair =
    turn.retry_action?.startsWith("Repair context") ?? false;
  const paused = !usage && (state === "held" || state === "available");
  const newFinding = !item.dataset.retryState;
  item.dataset.retryState = state;
  item.className = "held";
  const note = document.createElement("div");
  note.className = "reply-note";
  note.dataset.paused = String(paused);
  note.dataset.usage = String(usage);
  note.dataset.state = state;
  if (paused || usage) {
    note.append(byId("reply-alert-icon").content.cloneNode(true));
  }
  const announcement = document.createElement("div");
  announcement.setAttribute("role", newFinding ? "alert" : "status");
  const title = document.createElement("strong");
  title.textContent = usage
    ? {
        available: "Memory usage finding",
        awaiting_decision: "Memory usage error",
        approved: "Repair approved",
        running: contextRepair ? "Repairing context" : "Repairing recall",
        complete: contextRepair
          ? "Memory use repaired"
          : "Memory recall repaired",
        declined: "Repair declined",
        failed: contextRepair
          ? "Context repair failed"
          : "Recall repair failed",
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
      ? state === "declined"
        ? "The patch was not applied. No repair or confirmation turn was sent."
        : contextRepair
          ? "The reply omitted required information because a recalled memory was not submitted. Repair only context inclusion on an isolated copy; stored memories stay unchanged."
          : "The reply omitted required information because native recall did not return every needed memory. Repair only recall breadth on an isolated copy; stored memories stay unchanged."
      : {
          memory_review_pending:
            "This reply would use a memory flagged for review.",
          memory_review_waiting:
            "The memory needed for this reply hasn’t passed review yet.",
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
    button.textContent = turn.retry_action ?? "Retry question";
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
  byId("workbench").href = data.workbench;
  byId("mode").textContent = data.title;
  const status = byId("replay-status");
  status.dataset.state = data.state;
  status.textContent = {
    running: "In progress",
    awaiting_decision: "Paused for repair decision",
    repairing: "Applying approved repair",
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
    if (turn.role === "held" || turn.role === "usage_repair") {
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
    if (turn.role === "held" || turn.role === "usage_repair") {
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
    const retryPending = data.turns?.some(
      (turn) =>
        ((turn.role === "held" && turn.reason === "memory_review_pending") ||
          turn.role === "usage_repair") &&
        ["available", "awaiting_decision", "approved", "running"].includes(
          turn.retry,
        ),
    );
    if (data.state !== "running" && data.review_finished && !retryPending)
      return;
  } catch {
    byId("notice").textContent = "Reconnecting to the local replay…";
    byId("notice").hidden = false;
  }
  setTimeout(refresh, 1000);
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
        protect_replies: byId("protect-replies").checked,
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
