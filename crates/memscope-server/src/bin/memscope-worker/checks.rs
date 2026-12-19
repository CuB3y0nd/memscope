//! Route private evaluator inputs directly to the shared check administration API.

use super::Failure;
use memscope_core::checks::CheckAdministration;
use memscope_protocol::check::review::VerifiedCheck;
use memscope_protocol::check::{
    ApproveRegisteredCheck, CheckRef, ImportReference, PrepareCheck, ReferenceSource, RunCheck,
};
use serde::Deserialize;
use serde_json::{Value, to_value};

/// Independent evidence frozen before either experimental copy can see the task.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Reference {
    check: CheckRef,
    texts: Vec<String>,
    source: ReferenceSource,
    public: bool,
}

/// One independent operation. The calling process owns an authorized Journal.
#[derive(Deserialize)]
#[serde(
    rename_all = "snake_case",
    tag = "method",
    content = "params",
    deny_unknown_fields
)]
pub(super) enum Request {
    /// Register an owner-reviewed requirement.
    Approve(Box<ApproveRegisteredCheck>),
    /// Resolve available evidence without changing it.
    Prepare(PrepareCheck),
    /// Commit the exact selected subject.
    Run(Box<RunCheck>),
    /// Authorize a separate, attributable reference.
    ImportReference(Box<ImportReference>),
    /// Freeze evidence for a future comparison.
    FreezeReference(Reference),
    /// Refresh the pending independent decision.
    Pending(String),
    /// Bind every judgment to its frozen request.
    Verify {
        /// Frozen independent check to verify.
        job_id: String,
        /// Decisions citing the exact prepared evidence.
        decision: VerifiedCheck,
    },
    /// Reopen one exact result.
    Read(String),
    /// Revoke future admissions at this revision.
    Revoke(CheckRef),
}

impl Request {
    /// Execute through Core and preserve exact public and private outcomes.
    pub(super) async fn run(self, database: &str) -> Result<Value, Failure> {
        let admin = CheckAdministration::connect(database).await?;
        Ok(match self {
            Self::Approve(input) => to_value(admin.approve_registered_check(*input).await?)?,
            Self::Prepare(input) => to_value(admin.prepare(input).await?)?,
            Self::Run(input) => to_value(admin.run(*input).await?)?,
            Self::ImportReference(input) => to_value(admin.import_reference(*input).await?)?,
            Self::FreezeReference(Reference {
                check,
                texts,
                source,
                public,
            }) => {
                if public {
                    to_value(
                        admin
                            .freeze_comparison_reference(&check, texts, source)
                            .await?,
                    )?
                } else {
                    to_value(admin.freeze_reference(&check, texts, source).await?)?
                }
            }
            Self::Pending(job) => to_value(admin.pending(&job).await?)?,
            Self::Verify { job_id, decision } => to_value(admin.verify(&job_id, decision).await?)?,
            Self::Read(id) => to_value(admin.read(&id).await?)?,
            Self::Revoke(reference) => to_value(admin.revoke(&reference).await?)?,
        })
    }
}
