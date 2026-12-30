//! One typed request over a trusted local process pipe.
//!
//! The owner supplies database grants at launch. No HTTP route, application,
//! or Analyst can select databases, execute a process, or send these requests.

mod checks;
mod comparisons;
mod protection;
mod provider;
mod repairs;

use std::env;
use std::io::{self, Read};
use std::path::PathBuf;

use memscope_core::{experiments, memory, operations};
use memscope_protocol::evidence::SnapshotManifest;
use memscope_protocol::finding::FindingRef;
use serde::Deserialize;
use serde_json::to_value;

/// Propagate local failures to the supervisor without retrying a side effect.
type Failure = Box<dyn std::error::Error>;

/// Responsibilities with different grants. The process handles exactly one of them.
#[derive(Deserialize)]
#[serde(
    rename_all = "snake_case",
    tag = "service",
    content = "request",
    deny_unknown_fields
)]
enum Request {
    /// Check administration or a detached independent decision.
    Check(Box<checks::Request>),
    /// A frozen plan and two independently authorized Journal connections.
    Experiment(Box<comparisons::Request>),
    /// Registration or execution of an already approved change.
    Repair(Box<repairs::Request>),
    /// Read picker choices from the owner's connected subscription accounts.
    DiscoverModels {},
    /// An account turn admitted under one exact Journal reservation.
    Codex(Box<provider::Request>),
    /// An isolated Kimi Code turn admitted under one exact reservation.
    Kimi(Box<provider::Request>),
    /// Enroll an independently approved public check for estimated dispatch.
    Enroll(memscope_protocol::check::CheckRef),
    /// Reserve a single turn on the exact budget revision before egress.
    Reserve {
        /// Budget revision seen by the authorized supervisor.
        revision: String,
        /// Initial unmetered receipt bound to current evidence.
        receipt: Box<operations::UsageReceipt>,
    },
    /// Record the independent verdict on an exact proposed task pair.
    ReviewTasks(Box<experiments::TaskReview>),
    /// Read the qualified source references for independent repair review.
    RepairSources(FindingRef),
    /// Read the qualified source evidence of the related repair records.
    RelatedRepairSources(FindingRef),
    /// Report an interruption without exposing owner diagnostics.
    Interrupt(FindingRef),
    /// Publish the private index of confirmed versions for one deployment.
    WatchMemoryProtection(protection::Request),
    /// Measured work on an existing subject.
    Usage(Box<operations::UsageReceipt>),
    /// Resolve a trusted snapshot against the owner's local artifacts.
    Snapshot {
        /// Immutable inventory and authorized cutoff.
        manifest: Box<SnapshotManifest>,
        /// Owner-only artifact directory.
        directory: PathBuf,
    },
}

/// Bound private input before deserialization or storage access.
#[tokio::main(flavor = "current_thread")]
async fn main() -> std::process::ExitCode {
    match dispatch().await {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            std::process::ExitCode::FAILURE
        }
    }
}

/// Print only the display form of owner errors, without debug payloads.
async fn dispatch() -> Result<(), Failure> {
    const MAX_BYTES: u64 = 256 * 1024;
    let mut bytes = Vec::new();
    io::stdin()
        .lock()
        .take(MAX_BYTES + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() as u64 > MAX_BYTES || env::args_os().len() != 1 {
        return Err("expected one bounded private request on stdin".into());
    }
    let request = serde_json::from_slice(&bytes)?;
    let database = env::var("DATABASE_URL").map_err(|_| "owner connection required")?;
    let result = match request {
        Request::Codex(call) => provider::run_codex(*call, &database).await?,
        Request::Kimi(call) => provider::run_kimi(*call, &database).await?,
        Request::Check(req) => req.run(&database).await?,
        Request::Experiment(req) => req.run(&database).await?,
        Request::Repair(req) => req.run(&database).await?,
        Request::DiscoverModels {} => provider::refresh(&database).await?,
        Request::Enroll(check) => to_value(operations::enroll(&database, &check).await?)?,
        Request::Reserve { revision, receipt } => serde_json::json!({
            "attempt_id":operations::reserve_turn(&database,&revision,*receipt).await?
        }),
        Request::ReviewTasks(review) => to_value(review.record(&database).await?)?,
        Request::RepairSources(finding) => {
            to_value(experiments::repair_sources(&database, &finding).await?)?
        }
        Request::RelatedRepairSources(finding) => {
            serde_json::json!({
                "records": experiments::related_repair_sources(&database, &finding).await?
            })
        }
        Request::Interrupt(finding) => {
            experiments::interrupt(&database, &finding).await?;
            serde_json::json!({})
        }
        Request::WatchMemoryProtection(request) => return request.run(&database).await,
        Request::Usage(receipt) => {
            serde_json::json!({"attempt_id":operations::record_usage(&database, *receipt).await?})
        }
        Request::Snapshot {
            manifest,
            directory,
        } => {
            if serde_json::to_vec(&manifest)?.len() > 64 * 1024 {
                return Err("snapshot manifest exceeds 64 KiB".into());
            }
            to_value(memory::import_snapshot(&database, *manifest, &directory).await?)?
        }
    };
    serde_json::to_writer(io::stdout().lock(), &result)?;
    Ok(())
}
