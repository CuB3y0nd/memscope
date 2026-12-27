//! Registered questions, source capabilities and independent input policy.

use memscope_protocol::check::{
    ApproveRegisteredCheck, CheckMode, CheckPreset, CheckQuestion, CheckTemplate,
};
use memscope_protocol::investigation::{
    InvestigationEvidenceKind, InvestigationSettings, InvestigationTrigger,
};
use sqlx::{PgConnection, types::Json};

use super::administration::{Binding, CheckError, valid_text};
use super::submission::fingerprint;
use crate::journal::{BackendObservation, BackendProfile};

/// Version of the evidence qualification and independent review contract.
pub(super) const METHOD_VERSION: u16 = 1;

/// A supported question and the observed subject that can supply its evidence.
#[derive(Clone, Copy)]
pub(super) struct Profile {
    /// Transport-neutral preset selected at approval.
    pub(super) preset: CheckPreset,
    /// Stable identifier stored in the Journal.
    pub(super) key: &'static str,
    /// Capture role authorized to supply this subject.
    pub(super) source_kind: &'static str,
    /// Matching event payload kind.
    pub(super) subject_kind: &'static str,
    /// Default independent review condition.
    pub(super) statement: &'static str,
    /// Operator-facing preset label.
    name: &'static str,
}

impl From<CheckPreset> for Profile {
    fn from(preset: CheckPreset) -> Self {
        let (key, name, source_kind, subject_kind, statement) = match preset {
            CheckPreset::SourceFidelity => (
                "source_fidelity",
                "Memory Integrity",
                "backend",
                "mutation",
                "Does the stored memory preserve the meaning of its sources, including material facts, attribution, timing, uncertainty, and conditions, without adding unsupported claims or losing information needed for later decisions?",
            ),
            CheckPreset::TaskCompletion => (
                "task_completion",
                "Task Completion",
                "execution",
                "task_result",
                "Did the task reach a completed outcome?",
            ),
            CheckPreset::TaskBehavior => (
                "task_behavior",
                "Task Behavior",
                "execution",
                "task_result",
                "The actual answer must meet the task requirements and agree with the independent reference facts without introducing conflicting claims.",
            ),
            CheckPreset::StateTransition => (
                "state_transition",
                "Memory State Evolution",
                "backend",
                "mutation",
                "Does the stored version reflect the facts and qualifications established by the authorized notice? For an update, preserve unaffected facts from the previous version. Keep the stated timing and scope, including any distinction between current, future, and historical information. Return an inconclusive judgment if a material fact needed to decide is missing.",
            ),
            CheckPreset::EffectiveState => (
                "effective_state",
                "Effective State",
                "backend",
                "state_observed",
                "Preserve current facts and distinguish historical facts and future intentions from current or completed events as required by the independent reference.",
            ),
            CheckPreset::RecallCoverage => (
                "recall_coverage",
                "Recall Coverage",
                "backend",
                "retrieval",
                "Does the complete native response support each independently required fact?",
            ),
            CheckPreset::ContextCoverage => (
                "context_coverage",
                "Context Coverage",
                "execution",
                "context_use",
                "Do the memory fragments in the selected model request support each independently required fact?",
            ),
        };
        Self {
            preset,
            key,
            name,
            source_kind,
            subject_kind,
            statement,
        }
    }
}

impl TryFrom<String> for Profile {
    type Error = CheckError;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let preset: CheckPreset = serde_json::from_value(serde_json::Value::String(value))
            .map_err(|_| CheckError::Unsupported)?;
        Ok(Self::from(preset))
    }
}

impl Profile {
    /// Reference checks need a verified source of input for every selected subject.
    pub(super) fn requires_reference(self) -> bool {
        !matches!(
            self.preset,
            CheckPreset::SourceFidelity
                | CheckPreset::TaskCompletion
                | CheckPreset::StateTransition
        )
    }

    /// A question supplies text to the reviewer without changing the approved evidence.
    pub(super) fn question(self, question: &CheckQuestion) -> &str {
        match question {
            CheckQuestion::Preset => self.statement,
            CheckQuestion::Custom { text } => text,
        }
    }

    /// Only confirmed writes currently expose scoped investigation relationships.
    fn investigation_evidence(self) -> &'static [InvestigationEvidenceKind] {
        if self.preset == CheckPreset::StateTransition {
            &[
                InvestigationEvidenceKind::StoredMemory,
                InvestigationEvidenceKind::SourceMessage,
                InvestigationEvidenceKind::PreviousMemory,
            ]
        } else if self.preset == CheckPreset::SourceFidelity {
            &[
                InvestigationEvidenceKind::StoredMemory,
                InvestigationEvidenceKind::SourceMessage,
                InvestigationEvidenceKind::ModelUse,
            ]
        } else {
            &[]
        }
    }

    /// Resolve and store the same goal the operator saw before approval.
    pub(super) fn investigation_goal(self) -> &'static str {
        if self.preset == CheckPreset::SourceFidelity {
            "Which change would preserve the verified source, and what evidence is needed to verify that change?"
        } else {
            "What evidence explains the failed check, and what would verify a correction?"
        }
    }

    /// Every setting listed here must also be enforced at activation.
    pub(super) fn template(self) -> CheckTemplate {
        let evidence = self.investigation_evidence();
        CheckTemplate {
            name: self.name,
            preset: self.preset,
            source_kind: self.source_kind,
            subject_kind: self.subject_kind,
            continuous: !self.requires_reference(),
            custom_question: self.preset != CheckPreset::TaskCompletion,
            requires_reference: self.requires_reference(),
            statement: self.statement.into(),
            question: CheckQuestion::Preset,
            investigation_evidence: evidence.to_vec(),
            investigation: InvestigationSettings {
                question: Some(self.investigation_goal().to_owned()),
                trigger: InvestigationTrigger::Manual,
                initial_evidence: evidence.iter().copied().take(2).collect(),
            },
        }
    }

    /// Reject unqualified evidence choices before any subject or held material is read.
    pub(super) fn validate(
        request: &ApproveRegisteredCheck,
        owner: bool,
    ) -> Result<Self, CheckError> {
        let profile = Self::from(request.preset);
        let mandatory_supply = matches!(
            request.preset,
            CheckPreset::RecallCoverage | CheckPreset::ContextCoverage
        );
        if !owner && (request.private || mandatory_supply) {
            return Err(CheckError::Forbidden);
        }
        if request.mode == CheckMode::Continuous && profile.requires_reference() {
            return Err(CheckError::Unsupported);
        }
        let investigation = &request.investigation;
        let evidence = profile.investigation_evidence();
        if !valid_text(&request.name, 100)
            || request
                .basis
                .as_deref()
                .is_some_and(|basis| !valid_text(basis, 1024))
            || matches!(&request.question, CheckQuestion::Custom { text }
                if request.preset == CheckPreset::TaskCompletion || !valid_text(text, 1024))
            || (!profile.requires_reference()
                && (request.attestation_allowed || request.empty_reference_allowed))
            || request.fact_supply_verified != mandatory_supply
            || (request.preset == CheckPreset::ContextCoverage && !request.private)
            || investigation.question.as_deref().is_some_and(|text| {
                !valid_text(text, 1024)
                    || (evidence.is_empty() && text != profile.investigation_goal())
            })
            || investigation.initial_evidence.len() > evidence.len()
            || investigation
                .initial_evidence
                .iter()
                .enumerate()
                .any(|(index, kind)| {
                    !evidence.contains(kind)
                        || investigation.initial_evidence[..index].contains(kind)
                })
            || ((request.private || evidence.is_empty())
                && investigation.trigger != InvestigationTrigger::Manual)
        {
            return Err(CheckError::Invalid);
        }
        Ok(profile)
    }

    /// Bind the actual deployment's capture role. Observation-level coverage is checked later.
    pub(super) async fn verify_source(
        self,
        tx: &mut PgConnection,
        source: &str,
    ) -> Result<(), CheckError> {
        let (backend, complete_mapping) =
            sqlx::query_as::<_, (Option<Json<BackendProfile>>, bool)>(
                "SELECT backend_profile, complete_context_mapping FROM journal_sources
             WHERE source_id = $1 AND kind = $2",
            )
            .bind(source)
            .bind(self.source_kind)
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(CheckError::Invalid)?;
        if self.preset == CheckPreset::StateTransition {
            let trusted: bool = sqlx::query_scalar(
                "SELECT EXISTS (SELECT FROM journal_sources WHERE kind = 'execution'
                    AND trusted_change_subject IS NOT NULL)
                  AND EXISTS (SELECT FROM journal_sources WHERE source_id = $1
                    AND native_write_lifecycle IS NOT NULL)",
            )
            .bind(source)
            .fetch_one(&mut *tx)
            .await?;
            if !trusted {
                return Err(CheckError::Unsupported);
            }
        }
        if !self.supported(backend.as_deref(), complete_mapping) {
            return Err(CheckError::Unsupported);
        }
        Ok(())
    }

    /// Templates and admission share the same registered evidence capabilities.
    pub(super) fn supported(
        self,
        backend: Option<&BackendProfile>,
        complete_mapping: bool,
    ) -> bool {
        match self.preset {
            CheckPreset::SourceFidelity => {
                backend.is_some_and(BackendProfile::supports_write_sources)
            }
            CheckPreset::StateTransition => backend
                .is_some_and(|profile| profile.observations.contains(&BackendObservation::Write)),
            CheckPreset::RecallCoverage => backend
                .is_some_and(|profile| profile.observations.contains(&BackendObservation::Recall)),
            CheckPreset::ContextCoverage => complete_mapping,
            CheckPreset::TaskCompletion
            | CheckPreset::TaskBehavior
            | CheckPreset::EffectiveState => true,
        }
    }

    /// Pin review semantics across execution scopes. Source identities are checked per arm.
    pub(super) fn digest(
        self,
        question: &CheckQuestion,
        attestation: bool,
        empty: bool,
        supply: bool,
    ) -> Result<[u8; 32], CheckError> {
        fingerprint(&(
            METHOD_VERSION,
            self.preset,
            self.question(question),
            question,
            attestation,
            empty,
            supply,
        ))
    }
}

impl Binding {
    /// Do not reinterpret a retained approval under a different governing question or method.
    pub(super) fn verify_definition(&self) -> Result<(), CheckError> {
        let expected = self.profile.digest(
            &self.registered_question,
            self.attestation_allowed,
            self.empty_reference_allowed,
            self.fact_supply_verified,
        )?;
        if self.subject_kind != self.profile.subject_kind || self.definition_digest != expected {
            return Err(CheckError::Unsupported);
        }
        Ok(())
    }
}
