// Show each finding's current state and link to its Workbench evidence.
const stages = {
  queued: "Potential issue found",
  investigate: "Investigating",
  proposed: "Patch proposed",
  untested: "Awaiting a test plan",
  compare: "Testing a patch",
  evaluate: "Checking test results",
  enroll: "Preparing a stopped copy",
  decision: "Needs your decision",
  declined: "Declined",
  apply: "Applying approved patch",
  recheck: "Replaying the tasks",
  reassess: "Checking the repaired answers",
  verified: "Repair verified",
  stopped: "Stopped",
};

export function externalLink(label, url) {
  const link = document.createElement("a");
  link.textContent = label;
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function showFindings(container, findings, complete) {
  if (!Object.keys(findings).length) {
    container.textContent = complete ? "No source discrepancies found." : "";
    return;
  }
  if (!container.querySelector(".finding")) container.replaceChildren();
  for (const [id, finding] of Object.entries(findings)) {
    let card = document.getElementById("finding-" + id);
    const signature = JSON.stringify(finding);
    if (card?.dataset.version === signature) continue;
    if (!card) {
      card = el("details", "", "finding");
      card.name = "finding";
      card.id = "finding-" + id;
      container.append(card);
    }
    card.dataset.version = signature;
    const [title, ...reason] = finding.summary.split("\n");
    const status = el("span", stages[finding.stage], "tag");
    const heading = el("summary", "", "finding-heading");
    heading.append(el("span", title), status);
    card.replaceChildren(heading);
    const body = el("div", "", "finding-body");
    body.append(el("p", reason.join(" ")));
    if (finding.stage === "stopped") {
      body.append(el("p", finding.message, "finding-progress"));
    }
    body.append(externalLink("Open finding ↗", finding.summary_url));
    card.append(body);
  }
}
