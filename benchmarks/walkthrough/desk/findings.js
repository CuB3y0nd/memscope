// Each finding gets its own history and control links.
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

function answerMarkup(answer) {
  const content = el("div", "", "reply markdown");
  if (answer.answer_html !== undefined) content.innerHTML = answer.answer_html;
  else content.textContent = answer.reply;
  return content;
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
    const evidenceOpen = card?.querySelector("details")?.open ?? false;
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
    body.append(
      el("p", reason.join(" ")),
      el("p", finding.message, "finding-progress"),
    );
    card.append(body);
    if (finding.history?.length > 1) {
      const trail = el("ol", "", "work-trail");
      trail.setAttribute("aria-label", "Completed steps for this finding");
      for (const stage of finding.history.slice(0, -1)) {
        if (["queued", "investigate", "proposed", "compare", "decision", "apply"].includes(stage))
          trail.append(el("li", stages[stage]));
      }
      if (trail.childElementCount) body.append(trail);
    }
    if (finding.replacement || finding.answers?.length) {
      const details = el("details", "");
      details.open = evidenceOpen;
      details.append(el("summary", "Patch and test evidence"));
      if (finding.replacement)
        details.append(
          el("p", "Stored " + finding.before, "removed"),
          el("p", "Proposed " + finding.replacement, "added"),
        );
      for (const answer of finding.answers ?? []) {
        details.append(
          el("h4", [answer.arm, answer.task].filter(Boolean).join(" · ")),
          el(
            "span",
            answer.met_requirement === true
              ? "Met the requirement"
              : answer.met_requirement === false
                ? "Violated the requirement"
                : "Inconclusive",
            "tag",
          ),
          answerMarkup(answer),
        );
      }
      body.append(details);
    }
    const links = el("div", "", "finding-links");
    links.append(externalLink("Open finding ↗", finding.summary_url));
    if (finding.comparison_url)
      links.append(
        externalLink(
          finding.stage === "decision" ? "Review patch ↗" : "Open comparison ↗",
          finding.comparison_url,
        ),
      );
    body.append(links);
  }
}
