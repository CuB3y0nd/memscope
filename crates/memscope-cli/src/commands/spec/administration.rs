//! Local rule operations through the Journal owner connection.

use std::env;
use std::error::Error;
use std::path::PathBuf;

use clap::Subcommand;
use memscope_core::{RecallInputBinding, RecallSelection, RuleAdministration};
use memscope_protocol::{EventRef, JournalPosition};

use super::{has_source_extension, read_json, read_source};

/// Privileged operations. Each command uses the initialized local Journal.
#[derive(Subcommand)]
pub(in crate::commands) enum RuleAction {
    /// Approve a local Selected rule without running it.
    Approve {
        /// Standalone MemSpec source file.
        file: PathBuf,
        /// Name of the declaration to approve.
        #[arg(long)]
        rule: String,
        /// Registered source identity for the declared observation kind.
        #[arg(long)]
        source: String,
        /// Independent justification for the approved obligation.
        #[arg(long)]
        basis: String,
    },
    /// Evaluate an approved rule on an exact recorded task result.
    Evaluate {
        /// Previously approved binding identity.
        #[arg(long)]
        rule_id: String,
        /// Registered Execution Hook identity.
        #[arg(long)]
        source: String,
        /// Source-local event ID of the recorded task result.
        #[arg(long)]
        event: String,
        /// Inclusive Journal position, as a canonical decimal string.
        #[arg(long)]
        through: String,
    },
    /// Approve a private independent input for a frozen rule.
    ApproveInput {
        /// Private JSON containing the named collection and verified provenance.
        file: PathBuf,
        /// Previously approved retrieval binding.
        #[arg(long)]
        rule_id: String,
    },
    /// Bind an approved input to one actual recall before semantic review.
    SelectRecall {
        /// Previously approved retrieval binding.
        #[arg(long)]
        rule_id: String,
        /// Registered Backend Adapter identity.
        #[arg(long)]
        source: String,
        /// Source-local event ID of the recorded retrieval.
        #[arg(long)]
        event: String,
        /// Inclusive committed position for the selected evidence.
        #[arg(long)]
        through: String,
        /// Previously approved independent input. Omit when unavailable.
        #[arg(long, requires = "basis")]
        input_id: Option<String>,
        /// Why the independent input applies to this actual search.
        #[arg(long, requires = "input_id")]
        basis: Option<String>,
        /// Verified evidence of the full native response. Omit to leave coverage unknown.
        #[arg(long)]
        coverage_basis: Option<String>,
    },
    /// Resolve a pending request again using current approval and evidence.
    PrepareCheck {
        /// Exact identity returned when the observation was selected.
        #[arg(long)]
        check_id: String,
    },
    /// Record the independent review of an exact pending check.
    VerifyCheck {
        /// Privately reviewed judgment with the exact request digest.
        file: PathBuf,
        /// Selected check to finalize.
        #[arg(long)]
        check_id: String,
    },
    /// Read a stored private check with the Journal owner connection.
    ReadCheck {
        /// Exact stored check identifier.
        #[arg(long)]
        check_id: String,
    },
    /// Stop new selections for an approval while keeping existing results.
    Revoke {
        /// Previously approved binding identity.
        #[arg(long)]
        rule_id: String,
    },
}

impl RuleAction {
    /// Run the local administrative command using DATABASE_URL and print JSON.
    ///
    /// # Errors
    /// Reports missing configuration, validation and storage failures.
    pub(in crate::commands) fn run(self) -> Result<(), Box<dyn Error>> {
        let database_url = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let admin = RuleAdministration::connect(&database_url).await?;
            match self {
                Self::Approve {
                    file,
                    rule,
                    source,
                    basis,
                } => {
                    if !has_source_extension(&file) || !std::fs::symlink_metadata(&file)?.is_file()
                    {
                        return Err("expected one regular .mspec file".into());
                    }
                    let original = read_source(&file)?;
                    let rule_id = admin.approve(&original, &rule, &source, &basis).await?;
                    println!("{}", serde_json::to_string(&rule_id)?);
                }
                Self::Evaluate {
                    rule_id,
                    source,
                    event,
                    through,
                } => {
                    let through = JournalPosition::try_from(through)?;
                    let subject = EventRef {
                        source_id: source,
                        event_id: event,
                    };
                    let result = admin.evaluate(&rule_id, subject, through).await?;
                    println!("{}", serde_json::to_string(&result)?);
                }
                Self::ApproveInput { file, rule_id } => {
                    let input = read_json(&file)?;
                    let input_id = admin.approve_input(&rule_id, input).await?;
                    println!("{}", serde_json::to_string(&input_id)?);
                }
                Self::SelectRecall {
                    rule_id,
                    source,
                    event,
                    through,
                    input_id,
                    basis,
                    coverage_basis,
                } => {
                    let prepared = admin
                        .select_recall(RecallSelection {
                            rule_id,
                            subject: EventRef {
                                source_id: source,
                                event_id: event,
                            },
                            through: JournalPosition::try_from(through)?,
                            input: input_id
                                .zip(basis)
                                .map(|(input_id, basis)| RecallInputBinding { input_id, basis }),
                            coverage_basis,
                        })
                        .await?;
                    println!("{}", serde_json::to_string(&prepared)?);
                }
                Self::VerifyCheck { file, check_id } => {
                    let result = admin.verify_check(&check_id, read_json(&file)?).await?;
                    println!("{}", serde_json::to_string(&result)?);
                }
                Self::PrepareCheck { check_id } => {
                    let prepared = admin.prepare_check(&check_id).await?;
                    println!("{}", serde_json::to_string(&prepared)?);
                }
                Self::ReadCheck { check_id } => {
                    let result = admin.read_private_check(&check_id).await?;
                    println!("{}", serde_json::to_string(&result)?);
                }
                Self::Revoke { rule_id } => {
                    admin.revoke(&rule_id).await?;
                    println!("null");
                }
            }
            Ok(())
        })
    }
}
