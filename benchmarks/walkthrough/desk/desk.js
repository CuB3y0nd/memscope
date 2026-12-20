import { externalLink, showFindings } from "./findings.js";

// This capability starts one fictional run. It cannot log in to MemScope.
const key = "operations-desk";
if (location.hash) {
  sessionStorage.setItem(key, location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const headers = {
  Authorization: "Bearer " + (sessionStorage.getItem(key) ?? ""),
};
const byId = (id) => document.getElementById(id);
const cases = {
  juniper: "A disputed refund amount and the carton count for a return.",
  kestrel: "A time-sensitive shipment waiting on a quality release.",
  willow: "A vendor claim about certification for a lot of containers.",
  harbor: "A disputed payee change on a rental invoice.",
  maple: "A contractor requests a report with restricted annexes.",
  atlas: "An approved return and the status of the refund.",
};
function choices(data) {
  if (byId("cases").childElementCount) return;
  for (const [key, description] of Object.entries(cases)) {
    if (!data[key]) continue;
    const option = document.createElement("label");
    option.className = "option";
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "case";
    radio.value = key;
    radio.checked = key === "juniper";
    radio.required = true;
    const title = document.createElement("strong");
    title.textContent = data[key];
    const words = document.createElement("span");
    words.append(title, description);
    option.append(radio, words);
    byId("cases").append(option);
  }
}
let selectedFinding;

function messages(turns, findings) {
  const log = byId("log");
  log.hidden = turns.length === 0;
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  for (const turn of turns.slice(log.childElementCount)) {
    const item = document.createElement("li");
    item.className = turn.role === "operator"
      ? "operator"
      : turn.operation === "save_note" ? "receipt" : "answer";
    const content = document.createElement(item.className === "answer" ? "div" : "p");
    if (item.className === "answer") {
      content.className = "markdown";
      if (turn.answer_html !== undefined) content.innerHTML = turn.answer_html;
      else content.textContent = turn.text;
    } else {
      content.textContent = turn.text;
    }
    item.append(content);
    log.append(item);
  }
  turns.forEach((turn, index) => {
    if (turn.role !== "agent") return;
    const item = log.children[index];
    if (turn.operation === "task" && turn.timeline) {
      const previous = item.querySelector(".timeline-link");
      if (!previous) {
        const link = externalLink("View answer timeline ↗", turn.timeline);
        link.className = "timeline-link";
        item.append(link);
      }
      return;
    }
    if (!turn.memories?.length) return;
    const signature = JSON.stringify(turn.memories);
    if (item.dataset.memories === signature) return;
    item.dataset.memories = signature;
    if (turn.memories.length === 1) {
      item.replaceChildren(externalLink(turn.text + " ↗", turn.memories[0]));
    } else {
      const links = document.createElement("span");
      links.className = "saved-links";
      links.append(turn.text);
      turn.memories.forEach((url, index) => {
        links.append(externalLink(`Memory ${index + 1} ↗`, url));
      });
      item.replaceChildren(links);
    }
  });
  for (const [id, finding] of Object.entries(findings)) {
    const note = log.children[finding.source_turn];
    if (note && !note.querySelector('[data-finding="' + id + '"]')) {
      const link = document.createElement("a");
      link.className = "finding-marker";
      link.href = "#finding-" + id;
      link.textContent = finding.summary.split("\n")[0];
      link.setAttribute("aria-label", "View finding: " + link.textContent);
      link.dataset.finding = id;
      link.addEventListener("click", (event) => {
        const card = byId("finding-" + id);
        if (!card) return;
        event.preventDefault();
        selectedFinding = id;
        document.querySelectorAll(".finding[data-selected], .finding-marker[aria-current]").forEach((previous) => {
          previous.removeAttribute("data-selected");
          previous.removeAttribute("aria-current");
        });
        card.setAttribute("data-selected", "");
        link.setAttribute("aria-current", "true");
        card.scrollIntoView({ block: "nearest" });
        card.querySelector("h3").focus({ preventScroll: true });
      });
      note.append(link);
    }
  }
  if (follow) log.scrollTop = log.scrollHeight;
}

function replayProgress({ turns, conversation_done: done, error }) {
  const [state, label] = done
    ? ["complete", "Replay complete"]
    : error
      ? ["interrupted", "Replay interrupted"]
      : turns.length
        ? ["running", "Replaying"]
        : ["preparing", "Preparing replay"];
  const status = byId("replay-status");
  if (status.dataset.state !== state) {
    status.dataset.state = state;
    status.textContent = label;
  }
  const count = byId("count");
  count.hidden = !done;
  if (!done) return;
  const receipts = turns.filter((t) => t.role === "agent" && t.operation === "save_note").length;
  const answers = turns.filter((t) => t.role === "agent" && t.operation === "task").length;
  const saveCount = receipts + (receipts === 1 ? " save" : " saves");
  const answerCount = answers + (answers === 1 ? " answer" : " answers");
  count.textContent = saveCount + " · " + answerCount;
}
function display(data) {
  const ready = !data.scenario;
  byId("workbench").href = data.workbench;
  byId("budget-workbench").href = new URL("/setup", data.workbench).href;
  byId("start").hidden = !ready;
  byId("running").hidden = ready;
  if (ready) {
    choices(data.choices);
    return;
  }
  messages(data.turns, data.findings);
  replayProgress(data);
  byId("empty").hidden = data.turns.length > 0 || Boolean(data.error);
  if (byId("monitor").textContent !== data.monitor)
    byId("monitor").textContent = data.monitor;
  const error = byId("error");
  error.hidden = !data.error;
  if (error.textContent !== (data.error ?? ""))
    error.textContent = data.error ?? "";
  const count = Object.keys(data.findings).length;
  const findingCount = byId("finding-count");
  findingCount.hidden = count === 0;
  findingCount.textContent = count + (count === 1 ? " finding" : " findings");
  showFindings(byId("findings"), data.findings, data.checks_complete, selectedFinding);
}
function notice(message) {
  byId("notice").hidden = false;
  byId("notice").textContent = message;
}
let timer;
async function load() {
  clearTimeout(timer);
  try {
    const response = await fetch("/status", { headers });
    if (response.status === 403)
      return notice(
        "Use the private Agent replay link from the launch window.",
      );
    if (!response.ok) throw new Error();
    const data = await response.json();
    byId("notice").hidden = true;
    display(data);
    timer = setTimeout(load, data.scenario ? 850 : 3000);
  } catch {
    notice(
      "The simulation is unavailable. Check that the launcher is still running.",
    );
    timer = setTimeout(load, 4000);
  }
}
document.querySelector("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (byId("run").disabled) return;
  byId("run").disabled = true;
  const form = new FormData(event.target);
  try {
    const res = await fetch("/start", {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({
        scenario: form.get("case"),
      }),
    });
    if (!res.ok && res.status !== 409) throw new Error();
    await load();
  } catch {
    clearTimeout(timer);
    notice(
      "Could not confirm the start. Reload to see the status before trying again.",
    );
  }
});
await load();
