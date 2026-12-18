//! Verify the offline Analyst connection without sending a model Turn.

#[cfg(unix)]
mod prepared;

use memscope_core::analyst::{AnalystRuntime, AppServer, AppServerError};
use memscope_protocol::check::{CheckOutcome, CheckResult};
use memscope_protocol::evidence::JournalPosition;
use memscope_protocol::finding::{FindingDetail, FindingRef};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeSet, error::Error, io, path::PathBuf};
use thiserror::Error as ThisError;
use tokio::process::{ChildStdin, ChildStdout};
use uuid::Uuid;

/// A bounded preflight failure without raw peer-provided messages.
#[derive(Debug, ThisError)]
enum PreflightError {
    /// The App Server rejected or failed an operation.
    #[error(transparent)]
    AppServer(#[from] AppServerError),
    /// A preflight invariant did not hold.
    #[error(transparent)]
    Check(#[from] io::Error),
}

/// Fail an acceptance check without printing raw App Server messages.
fn require(condition: bool, message: &'static str) -> io::Result<()> {
    if condition {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}

/// Maximum pages of feature inventory examined within the App Server deadline.
const FEATURE_PAGE_LIMIT: usize = 10;

/// Maximum feature records per bounded reply.
const FEATURES_PER_PAGE: usize = 30;

/// Verify the server's loaded settings and normalized features for this Thread.
///
/// The configured feature values can be overridden by runtime normalization.
/// Read the effective feature inventory in addition to the config document.
async fn verify_settings(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    thread_id: &str,
) -> Result<(), PreflightError> {
    let response = client
        .request("config/read", &json!({"cwd": "/work"}))
        .await?;
    let config = &response["config"];
    require(
        config["sandbox_mode"] == "read-only"
            && config["approval_policy"] == "never"
            && config["web_search"] == "disabled"
            && config["memories"]["generate_memories"] == false
            && config["memories"]["use_memories"] == false,
        "App Server did not load the offline approval, sandbox, web or memory policy",
    )?;

    let mut disabled = BTreeSet::from([
        "apps",
        "code_mode",
        "plugins",
        "shell_snapshot",
        "shell_tool",
    ]);
    let mut cursor = Value::Null;
    for _ in 0..FEATURE_PAGE_LIMIT {
        let response = client
            .request(
                "experimentalFeature/list",
                &json!({"threadId": thread_id, "limit": FEATURES_PER_PAGE, "cursor": cursor}),
            )
            .await?;
        let entries = response["data"]
            .as_array()
            .ok_or_else(|| io::Error::other("App Server omitted the Thread feature inventory"))?;
        for entry in entries {
            if let Some(name) = entry["name"].as_str()
                && disabled.remove(name)
            {
                require(
                    entry["enabled"] == false,
                    "App Server enabled a capability prohibited by the offline Thread policy",
                )?;
            }
        }
        if disabled.is_empty() {
            return Ok(());
        }
        let Some(next) = response["nextCursor"].as_str() else {
            break;
        };
        require(
            cursor != next,
            "App Server repeated a Thread feature cursor",
        )?;
        cursor = json!(next);
    }
    Err(
        io::Error::other("App Server did not qualify all required disabled Thread capabilities")
            .into(),
    )
}

/// The positive and negative controls passed by the host. The relay enforces
/// independently admitted arguments and keeps its read credential on the host.
struct EvidenceFixtures {
    /// The authorized Run and its recorded sibling.
    runs: [String; 2],
    /// The authorized Check, its sibling, a held result, and a missing result.
    checks: [String; 4],
    /// Exact public Finding revisions for the authorized Check and its sibling.
    findings: [FindingRef; 2],
    /// Fixed inclusive position shared by the admitted task and check.
    through: JournalPosition,
}

/// Call one MCP read on the isolated Thread and relay.
async fn read_tool(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    thread_id: &str,
    tool: &str,
    arguments: Value,
) -> Result<Value, AppServerError> {
    client
        .request(
            "mcpServer/tool/call",
            &json!({
                "threadId": thread_id,
                "server": "memscope",
                "tool": tool,
                "arguments": arguments
            }),
        )
        .await
}

/// Inspect one exact reference and omit any content selection.
async fn inspect(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    thread_id: &str,
    reference: Value,
) -> Result<Value, AppServerError> {
    read_tool(
        client,
        thread_id,
        "inspect_evidence",
        json!({ "reference": reference }),
    )
    .await
}

/// Require a successful evidence reply with structured content.
fn verified_evidence(mut reply: Value) -> Result<Value, PreflightError> {
    require(
        reply.get("isError") == Some(&Value::Bool(false)),
        "App Server did not return a successful Journal tool result",
    )?;
    reply
        .as_object_mut()
        .and_then(|response| response.remove("structuredContent"))
        .ok_or_else(|| io::Error::other("App Server omitted the Journal result").into())
}

/// Prepare the initial investigation metadata from the exact granted reads.
/// Reject a Finding or Check that differs from the admitted subject and cut.
fn investigation_intake(
    finding: &FindingDetail,
    check: &CheckResult,
    granted_run: &Value,
) -> io::Result<Value> {
    let observation = &finding.finding;
    require(
        check.check_id == observation.check_id
            && check.subject == observation.subject
            && check.check == observation.check
            && check.through == observation.through
            && check.outcome == CheckOutcome::Violated,
        "App Server Finding did not identify the admitted violation",
    )?;
    Ok(json!({
        "goal": "Use the granted run and check to report a falsifiable hypothesis and any evidence gaps.",
        "finding": {"id": observation.id, "revision": observation.revision},
        "check_id": check.check_id,
        "check": check.check,
        "subject": check.subject,
        "through": check.through,
        "current": finding.current,
        "granted_run": granted_run,
    }))
}

/// Use the same verified, logged-out ephemeral Thread and exact tool
/// inventory boundary for both isolated MCP exercises.
async fn offline_thread(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    expected: &[&str],
) -> Result<String, PreflightError> {
    // This check never starts a turn or uses an account. Stop if the peer
    // reports either kind of activity, even during the final stream drain.
    client.on_notification(|method, _| {
        !method.starts_with("turn/") && !method.starts_with("account/") && method != "error"
    });
    let info = client
        .request(
            "initialize",
            &json!({"clientInfo": {"name": "memscope-check", "version": "1"}}),
        )
        .await?;
    require(
        info["userAgent"]
            .as_str()
            .is_some_and(|agent| agent.contains("0.174.0")),
        "App Server did not report the pinned version",
    )?;
    client.notify("initialized", &json!({})).await?;

    let account = client.request("account/read", &json!({})).await?;
    require(
        account.get("account") == Some(&Value::Null),
        "offline App Server returned unexpected account data",
    )?;
    require(
        matches!(
            client.request("account/rateLimits/read", &json!({})).await,
            Err(AppServerError::Rejected { .. })
        ),
        "offline App Server did not reject an unauthenticated quota read",
    )?;
    start_thread(client, expected).await
}

/// Confirm effective feature settings and the complete MCP inventory for
/// each ephemeral Thread, even if a previous Thread passed.
async fn start_thread(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    expected: &[&str],
) -> Result<String, PreflightError> {
    let result = client
        .request(
            "thread/start",
            &json!({
                "ephemeral": true,
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "cwd": "/work"
            }),
        )
        .await?;
    let thread = &result["thread"];
    require(
        thread["ephemeral"] == true,
        "App Server did not create an ephemeral Thread",
    )?;
    let thread_id = thread["id"]
        .as_str()
        .filter(|id| !id.is_empty())
        .ok_or_else(|| io::Error::other("App Server did not return a Thread ID"))?;
    verify_settings(client, thread_id).await?;
    let inventory = client
        .request(
            "mcpServerStatus/list",
            &json!({
                "threadId": thread_id,
                "detail": "toolsAndAuthOnly"
            }),
        )
        .await?;
    require(
        inventory.get("nextCursor") == Some(&Value::Null)
            && inventory["data"].as_array().is_some_and(|servers| {
                let [server] = servers.as_slice() else {
                    return false;
                };
                server["name"] == "memscope"
                    && server["tools"].as_object().is_some_and(|tools| {
                        tools.len() == expected.len()
                            && expected.iter().all(|name| tools.contains_key(*name))
                    })
            }),
        "App Server did not expose exactly the permitted Journal tools",
    )?;
    Ok(thread_id.to_owned())
}

/// Verify a logged-out ephemeral Thread and return the admitted evidence reads.
async fn verify(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    fixtures: EvidenceFixtures,
) -> Result<Value, PreflightError> {
    let thread = offline_thread(client, &["inspect_evidence", "get_finding"]).await?;
    let thread_id = thread.as_str();
    let [approved_run, outside_grant_run] = fixtures.runs;
    let [
        approved_check,
        outside_grant_check,
        held_check,
        missing_check,
    ] = fixtures.checks;
    let through = fixtures.through;
    let [approved_finding, outside_grant_finding] = fixtures.findings;
    let finding = verified_evidence(
        read_tool(client, thread_id, "get_finding", json!(approved_finding)).await?,
    )?;
    let finding_detail = FindingDetail::deserialize(&finding)
        .map_err(|_| io::Error::other("App Server returned an invalid Finding detail"))?;
    require(
        finding_detail.finding.id == approved_finding.id
            && finding_detail.finding.revision == approved_finding.revision
            && finding_detail.finding.check_id == approved_check
            && finding_detail.finding.through == through,
        "App Server returned a Finding outside the admitted revision or cut",
    )?;
    let check = verified_evidence(
        inspect(
            client,
            thread_id,
            json!({"kind": "check", "check_id": finding_detail.finding.check_id}),
        )
        .await?,
    )?;
    require(
        check["kind"] == "check",
        "App Server did not return a Check",
    )?;
    let check_result = CheckResult::deserialize(&check["result"])
        .map_err(|_| io::Error::other("App Server returned an invalid Check result"))?;
    let run_reference = json!({"kind": "run", "run_id": approved_run, "through": through});
    let run = verified_evidence(inspect(client, thread_id, run_reference.clone()).await?)?;
    let intake = investigation_intake(&finding_detail, &check_result, &run_reference)?;
    denied(
        read_tool(
            client,
            thread_id,
            "get_finding",
            json!(outside_grant_finding),
        )
        .await,
    )?;
    for reference in [
        json!({"kind": "event", "reference": check_result.subject}),
        json!({"kind": "run", "run_id": approved_run}),
        json!({"kind": "run", "run_id": outside_grant_run, "through": through}),
        json!({"kind": "check", "check_id": outside_grant_check}),
    ] {
        denied(inspect(client, thread_id, reference).await)?;
    }
    // Both exact IDs are admitted by the fixture relay. The upstream public
    // read must deny the real held result without distinguishing its existence.
    let held = inspect(
        client,
        thread_id,
        json!({"kind": "check", "check_id": held_check}),
    )
    .await?;
    let missing = inspect(
        client,
        thread_id,
        json!({"kind": "check", "check_id": missing_check}),
    )
    .await?;
    require(
        held == missing
            && held["isError"] == true
            && held["structuredContent"] == json!({"error": "not_found"}),
        "App Server could distinguish a held result from a missing check",
    )?;
    Ok(json!({"run": run, "check": check, "finding": finding, "intake": intake}))
}

/// Require the relay to reject a well-formed request beyond the admitted grant.
fn denied(reply: Result<Value, AppServerError>) -> Result<(), PreflightError> {
    match reply {
        Err(AppServerError::Rejected { code: -32601 }) => Ok(()),
        Err(error) => Err(error.into()),
        Ok(_) => Err(
            io::Error::other("App Server read evidence outside the exact admitted grant").into(),
        ),
    }
}

/// Run the bounded offline preflight through the product Analyst runtime.
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn Error + Send + Sync>> {
    let mut arguments = std::env::args_os().skip(1);
    let relay = arguments
        .next()
        .map(PathBuf::from)
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing Journal relay path"))?;
    let image = arguments
        .next()
        .and_then(|value| value.into_string().ok())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing local image ID"))?;
    let attempt = arguments
        .next()
        .and_then(|value| value.to_str().and_then(|value| Uuid::parse_str(value).ok()))
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing valid attempt ID"))?;
    #[cfg(unix)]
    if arguments.len() == 1 {
        let reference = arguments
            .next()
            .and_then(|raw| raw.into_string().ok())
            .ok_or_else(|| io::Error::other("missing prepared Finding"))?;
        let evidence =
            prepared::run(&image, attempt, relay, serde_json::from_str(&reference)?).await?;
        serde_json::to_writer(io::stdout().lock(), &evidence)?;
        return Ok(());
    }
    let mut required = |reason| {
        arguments
            .next()
            .and_then(|value| value.into_string().ok())
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, reason))
    };
    let approved_run = required("missing approved fixture run")?;
    let through = JournalPosition::try_from(required("missing approved Journal position")?)
        .map_err(io::Error::other)?;
    let sibling_run = required("missing outside-grant fixture run")?;
    let approved_check = required("missing approved check")?;
    let sibling_check = required("missing outside-grant check")?;
    let held_check = required("missing held check")?;
    let missing_check = required("missing nonexistent check control")?;
    let findings: [FindingRef; 2] = serde_json::from_str(&required("missing Finding controls")?)?;
    require(arguments.next().is_none(), "unexpected preflight argument")?;
    let checks = [approved_check, sibling_check, held_check, missing_check];
    require(
        approved_run != sibling_run && checks.iter().collect::<BTreeSet<_>>().len() == checks.len(),
        "fixture runs and checks must differ",
    )?;
    require(
        findings[0].id != findings[1].id,
        "fixture Findings must differ",
    )?;
    let fixtures = EvidenceFixtures {
        runs: [approved_run, sibling_run],
        checks,
        findings,
        through,
    };
    let evidence = AnalystRuntime::new(&image, attempt)?
        .run(&relay, move |client| Box::pin(verify(client, fixtures)))
        .await?;
    serde_json::to_writer(io::stdout().lock(), &evidence)?;
    Ok(())
}
