# GitHub issue tracker

Use `gh` to track issues and specs in `CuB3y0nd/memscope`. Before creating the first issue in a session, check the target with `gh repo view --json nameWithOwner`. Use `--repo CuB3y0nd/memscope` to target the repository explicitly.

Follow the contribution guide when creating a work branch or opening a pull request. [Branch names](../../CONTRIBUTING.md#name-your-branch) · [Pull request titles and issue references](../../CONTRIBUTING.md#title-your-pull-request)

## Staged work

Claim the issue with `gh issue edit ISSUE --add-assignee @me`. When an issue spans several stages, group related changes by the outcome they deliver and use one branch and pull request per independently reviewable outcome. Link each pull request and its acceptance evidence on the issue after pushing. Mark the pull request ready when its acceptance checks pass. Keep the issue open until all of its acceptance criteria are met. [Pull request workflow](../../CONTRIBUTING.md#submit-a-pull-request)

## Issue operations

Replace `ISSUE`, `PARENT`, `CHILD`, and `BLOCKER` with GitHub issue numbers. Replace `TITLE` and `LABEL` with the values for the operation.

- Publish an issue or spec with `gh issue create --title "TITLE" --body-file "BODY_FILE"`. Replace `BODY_FILE` with the path to a temporary Markdown file containing the issue body.
- Fetch a ticket with `gh issue view ISSUE --json number,title,body,labels,comments`.
- List open tickets with `gh issue list --state open --json number,title,body,labels,comments`. Use `--label "LABEL"` or a different `--state` as needed.
- Update each issue whose acceptance criteria the pushed slice advances. Include the commit or pull request, verified results, and remaining acceptance work. Post the update with `gh issue comment ISSUE --body-file "BODY_FILE"`.
- Mark each completed acceptance checkbox in the issue body and link the evidence that covers it. Leave partially verified criteria open or split them into independently verifiable criteria.
- Add or remove a label with `gh issue edit ISSUE --add-label "LABEL"` or `gh issue edit ISSUE --remove-label "LABEL"`.
- To close a ticket, post the explanation with `gh issue comment`, then run `gh issue close ISSUE`.

## Parent issues and dependencies

- Link a child to its parent with `gh issue edit PARENT --add-sub-issue CHILD`. To link it during creation, use `gh issue create --parent PARENT`. If sub-issues are unavailable, add `Part of #PARENT` to the top of the child issue. [GitHub sub-issue API](https://docs.github.com/en/rest/issues/sub-issues)
- Record a blocker with `gh issue edit CHILD --add-blocked-by BLOCKER`. To add blockers during creation, use `gh issue create --blocked-by BLOCKER`. If dependencies are unavailable, list the blockers in a `Blocked by: #BLOCKER` line at the top of the child issue. [GitHub issue dependencies API](https://docs.github.com/en/rest/issues/issue-dependencies)
- A ticket is unblocked when its prerequisites are accepted or a maintainer explicitly records their replacement. Closing a superseded blocker alone does not satisfy acceptance. For native dependencies, inspect `gh issue view CHILD --json blockedBy` and count entries in `blockedBy.nodes` whose state is `OPEN`.

Mark replaced scope with `superseded`, link its replacement, and close it with a reason. Use `historical` for closed records of earlier verified work. Keep past evidence attached to its tested contract and disclose which criteria require reruns. Document spikes that can run while integration prerequisites are open.

## Pull requests as a triage surface

**PRs as a request surface: no.**

When the flag is `yes`, use the same triage labels and states for pull requests from external contributors. List them with `gh api --paginate 'repos/CuB3y0nd/memscope/pulls?state=open'` and exclude `OWNER`, `MEMBER`, and `COLLABORATOR` author associations. Read the body with `gh pr view`, the discussion with `gh pr view --comments`, and the diff with `gh pr diff`. Use `gh pr comment`, `gh pr edit`, and `gh pr close` for updates. Resolve a bare number with `gh pr view` first, then `gh issue view`.

## Wayfinding operations

- Use one issue labeled `wayfinder:map` for the map. Keep its notes, decisions, and open questions in the issue body.
- Link tickets as sub-issues and tag them `wayfinder:research`, `wayfinder:prototype`, `wayfinder:grilling`, or `wayfinder:task`. If sub-issues are unavailable, list the children in a task list in the map issue.
- Take the first open child in map order that has no assignee and no open blocker. List native children with `gh api --paginate repos/CuB3y0nd/memscope/issues/PARENT/sub_issues`. For a task-list map, read the children in task-list order.
- Claim a ticket with `gh issue edit ISSUE --add-assignee @me` as the session's first write.
- Resolve a ticket by commenting with the outcome, closing the issue, and adding a summary and link to the map's decisions.
