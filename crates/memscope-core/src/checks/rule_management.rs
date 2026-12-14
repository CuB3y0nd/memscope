//! Authorized, persistent editing and explicit approval of public rule bindings.

use memscope_protocol::{
    ApproveRuleDraft, BindingSource, ManagedRule, ProposedBinding, RuleDraft, RuleDraftRef,
    RuleDraftSummary, RuleManagement, RuleRef, SaveRuleDraft, SourceAnalysis, SourceDocument,
    SourceEnvironment,
};
use sqlx::PgConnection;
use sqlx::types::Json;
use uuid::Uuid;

use crate::Journal;

use super::access::CheckActor;
use super::administration::{PreparedApproval, RuleApproval, RuleError, valid_text};
use super::source;

/// Current saved revision and the exact revisions it could replace or has produced.
#[derive(sqlx::FromRow)]
struct SavedDraft {
    draft_id: Uuid,
    revision: i64,
    title: String,
    editor: String,
    source: String,
    source_digest: String,
    compiler_environment: Json<SourceEnvironment>,
    replaces_rule_id: Option<String>,
    replaces_revision: Option<i64>,
    binding: Option<Json<ProposedBinding>>,
    binding_digest: Option<String>,
    approval_id: Option<String>,
    approval_revision: Option<i64>,
    discarded: bool,
    request_digest: Vec<u8>,
}

impl SavedDraft {
    fn reference(&self) -> RuleDraftRef {
        RuleDraftRef {
            id: self.draft_id,
            revision: self.revision.to_string(),
        }
    }

    fn predecessor(&self) -> Option<RuleRef> {
        self.replaces_rule_id
            .as_ref()
            .zip(self.replaces_revision)
            .map(|(id, revision)| RuleRef {
                id: id.clone(),
                revision: revision.to_string(),
            })
    }

    fn approval(&self) -> Option<RuleRef> {
        self.approval_id
            .as_ref()
            .zip(self.approval_revision)
            .map(|(id, revision)| RuleRef {
                id: id.clone(),
                revision: revision.to_string(),
            })
    }

    /// Build a fresh static preview while verifying the immutable saved bytes.
    fn into_document(self) -> Result<RuleDraft, RuleError> {
        if self.discarded {
            return Err(RuleError::NotFound);
        }
        let draft = self.reference();
        let replaces = self.predecessor();
        let approval = self.approval();
        let document = SourceDocument {
            version: 0,
            source: self.source,
        };
        let analysis = source::analyze(&document, false)?;
        if analysis.digest != self.source_digest
            || analysis.environment != self.compiler_environment.0
        {
            return Err(RuleError::Conflict);
        }
        Ok(RuleDraft {
            draft,
            title: self.title,
            source: document.source,
            analysis,
            replaces,
            binding: self.binding.map(|binding| binding.0),
            binding_digest: self.binding_digest,
            approval,
        })
    }
}

impl Journal {
    /// Analyze code without saving it or evaluating an observation.
    ///
    /// # Errors
    /// Denies ungranted editing and rejects files beyond the compiler budget.
    pub fn analyze_rule_source(
        &self,
        token: &str,
        document: &SourceDocument,
        format: bool,
    ) -> Result<SourceAnalysis, RuleError> {
        self.rule_manager(token)?;
        source::analyze(document, format)
    }

    /// List the manager's saved drafts and the actual registered binding sources.
    ///
    /// # Errors
    /// Denies ungranted editing and reports storage failures.
    pub async fn rule_management(&self, token: &str) -> Result<RuleManagement, RuleError> {
        let actor = self.rule_manager(token)?;
        let drafts = sqlx::query_as::<_, (Uuid, String, String)>(
            "SELECT draft_id, revision::text, title
             FROM (SELECT DISTINCT ON (draft_id) draft_id, revision, title, approval_id, saved_at, discarded
                   FROM rule_drafts
                   WHERE editor = $1 ORDER BY draft_id, revision DESC) latest
             WHERE approval_id IS NULL AND NOT discarded ORDER BY saved_at DESC, draft_id LIMIT 64",
        )
        .bind(&actor.principal)
        .fetch_all(&self.pool)
        .await?
        .into_iter()
        .map(|(id, revision, title)| RuleDraftSummary {
            draft: RuleDraftRef { id, revision },
            title,
        })
        .collect();
        let sources = sqlx::query_as::<_, (String, String)>(
            "SELECT source_id, kind FROM journal_sources ORDER BY kind, source_id",
        )
        .fetch_all(&self.pool)
        .await?
        .into_iter()
        .map(|(id, kind)| BindingSource { id, kind })
        .collect();
        Ok(RuleManagement { drafts, sources })
    }

    /// Read the latest revision of the manager's saved draft.
    ///
    /// # Errors
    /// Rejects unauthorized or unavailable drafts and inconsistent stored source.
    pub async fn rule_draft(&self, token: &str, id: Uuid) -> Result<RuleDraft, RuleError> {
        let actor = self.rule_manager(token)?;
        draft(&self.pool, id, &actor.principal)
            .await?
            .into_document()
    }

    /// Read the source and policy at an exact public approval for review.
    ///
    /// # Errors
    /// Denies ungranted editing, unavailable and held bindings.
    pub async fn managed_rule(
        &self,
        token: &str,
        rule: &RuleRef,
    ) -> Result<ManagedRule, RuleError> {
        self.rule_manager(token)?;
        let mut connection = self.pool.acquire().await?;
        let (declaration, explanation) =
            super::explanation::visible_rule(&mut connection, rule).await?;
        let (
            source_id,
            basis,
            continuous,
            attestation_allowed,
            empty_reference_allowed,
            fact_supply_verified,
        ) = sqlx::query_as::<_, (String, String, bool, bool, bool, bool)>(
            "SELECT source_id, approval_basis, continuous_through IS NOT NULL,
                    attestation_allowed, empty_reference_allowed, fact_supply_verified
             FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2 AND NOT private",
        )
        .bind(&rule.id)
        .bind(&rule.revision)
        .fetch_optional(&mut *connection)
        .await?
        .ok_or(RuleError::NotFound)?;
        let mode = if continuous {
            memscope_protocol::CheckMode::Continuous
        } else {
            memscope_protocol::CheckMode::Selected
        };
        let document = SourceDocument {
            version: 0,
            source: explanation.declaration,
        };
        let analysis = source::analyze(&document, false)?;
        Ok(ManagedRule {
            source: document.source,
            binding: ProposedBinding {
                declaration,
                source_id,
                basis,
                mode,
                attestation_allowed,
                empty_reference_allowed,
                fact_supply_verified,
            },
            analysis,
        })
    }

    /// Append a source draft or a proposal. Only a proposal requires valid code and binding.
    /// Retries with identical bytes return the exact originally stored revision.
    ///
    /// # Errors
    /// Rejects invalid proposals, stale revisions, denied edits and conflicting request IDs.
    pub async fn save_rule_draft(
        &self,
        token: &str,
        request: SaveRuleDraft,
    ) -> Result<RuleDraft, RuleError> {
        let actor = self.rule_manager(token)?;
        source::validate_source(&request.source)?;
        if !valid_text(&request.title, 120) {
            return Err(RuleError::Invalid);
        }
        let fingerprint = super::evaluation::fingerprint(&request)?;
        let mut tx = self.pool.begin().await?;
        let lock = request.expected.as_ref().map_or_else(
            || format!("specification:create:{}", request.request_id),
            |expected| format!("specification:draft:{}", expected.id),
        );
        lock_revision(&mut tx, &lock).await?;
        if let Some(saved) =
            sqlx::query_as::<_, SavedDraft>(
                "SELECT d.*, prior.revision AS replaces_revision, approved.revision AS approval_revision
                 FROM rule_drafts d
                 LEFT JOIN rule_bindings prior ON prior.rule_id = d.replaces_rule_id
                 LEFT JOIN rule_bindings approved ON approved.rule_id = d.approval_id
                 WHERE d.request_id = $1",
            )
                .bind(request.request_id)
                .fetch_optional(&mut *tx)
                .await?
        {
            if saved.editor != actor.principal || saved.request_digest != fingerprint {
                return Err(RuleError::Conflict);
            }
            return saved.into_document();
        }
        let (id, revision) = if let Some(expected) = &request.expected {
            let saved = draft(&mut *tx, expected.id, &actor.principal).await?;
            if saved.reference() != *expected
                || saved.approval_id.is_some()
                || saved.discarded
                || saved.predecessor() != request.replaces
            {
                return Err(RuleError::Conflict);
            }
            (
                expected.id,
                saved.revision.checked_add(1).ok_or(RuleError::Invalid)?,
            )
        } else {
            (Uuid::new_v4(), 1)
        };
        if let Some(previous) = &request.replaces {
            let active: bool = sqlx::query_scalar(
                "SELECT EXISTS (SELECT 1 FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2
                   AND NOT private AND revoked_at IS NULL AND superseded_through IS NULL)"
            )
            .bind(&previous.id).bind(&previous.revision).fetch_one(&mut *tx).await?;
            if !active {
                return Err(RuleError::Conflict);
            }
        }
        let binding_digest = if let Some(binding) = &request.binding {
            prepare_binding(&request.source, binding)?
                .verify_source(&mut tx)
                .await?;
            Some(source::digest(&serde_json::to_vec(binding)?))
        } else {
            None
        };
        let source_digest = source::digest(request.source.as_bytes());
        let written = sqlx::query(
            "INSERT INTO rule_drafts (draft_id, revision, title, editor, source, source_digest,
             compiler_environment, replaces_rule_id, binding, binding_digest, request_id, request_digest)
             VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
             ON CONFLICT (request_id) DO NOTHING"
        )
        .bind(id).bind(revision).bind(&request.title).bind(&actor.principal).bind(&request.source)
        .bind(&source_digest).bind(Json(source::environment()))
        .bind(request.replaces.as_ref().map(|rule| rule.id.as_str()))
        .bind(request.binding.as_ref().map(Json)).bind(&binding_digest)
        .bind(request.request_id).bind(fingerprint)
        .execute(&mut *tx).await?;
        if written.rows_affected() != 1 {
            return Err(RuleError::Conflict);
        }
        let result = draft(&mut *tx, id, &actor.principal)
            .await?
            .into_document()?;
        tx.commit().await?;
        Ok(result)
    }

    /// Approve only the exact reviewed proposal and replace its expected predecessor atomically.
    ///
    /// # Errors
    /// Rejects stale bytes, invalid policy, ungranted management and lost scope.
    pub async fn approve_rule_draft(
        &self,
        token: &str,
        request: ApproveRuleDraft,
    ) -> Result<RuleRef, RuleError> {
        let actor = self.rule_manager(token)?;
        let mut tx = self.pool.begin().await?;
        lock_revision(
            &mut tx,
            &format!("specification:draft:{}", request.draft.id),
        )
        .await?;
        let saved = draft(&mut *tx, request.draft.id, &actor.principal).await?;
        if saved.reference() != request.draft
            || saved.discarded
            || saved.predecessor() != request.replaces
            || saved.source_digest != request.source_digest
            || saved.binding_digest.as_deref() != Some(request.binding_digest.as_str())
            || saved.compiler_environment.0 != source::environment()
        {
            return Err(RuleError::Conflict);
        }
        if let Some(approved) = saved.approval() {
            return Ok(approved);
        }
        let proposal = &saved.binding.as_ref().ok_or(RuleError::Invalid)?.0;
        if source::digest(saved.source.as_bytes()) != request.source_digest
            || source::digest(&serde_json::to_vec(proposal)?) != request.binding_digest
        {
            return Err(RuleError::Conflict);
        }
        let original = if let Some(previous) = &request.replaces {
            unchanged_source(&mut tx, previous, proposal, &saved.source).await?
        } else {
            None
        };
        let approved = prepare_binding(original.as_deref().unwrap_or(&saved.source), proposal)?
            .activate(&mut tx, &actor, request.replaces.as_ref())
            .await?;
        sqlx::query(
            "UPDATE rule_drafts SET approval_id = $3 WHERE draft_id = $1 AND revision = $2",
        )
        .bind(saved.draft_id)
        .bind(saved.revision)
        .bind(&approved.id)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(approved)
    }

    /// Close an exact draft revision without activating or altering an approved binding.
    ///
    /// # Errors
    /// Rejects ungranted, stale or already approved drafts.
    pub async fn discard_rule_draft(
        &self,
        token: &str,
        expected: &RuleDraftRef,
    ) -> Result<(), RuleError> {
        let actor = self.rule_manager(token)?;
        let mut tx = self.pool.begin().await?;
        lock_revision(&mut tx, &format!("specification:draft:{}", expected.id)).await?;
        let saved = draft(&mut *tx, expected.id, &actor.principal).await?;
        if saved.reference() != *expected || saved.approval_id.is_some() {
            return Err(RuleError::Conflict);
        }
        sqlx::query(
            "UPDATE rule_drafts SET discarded = true WHERE draft_id = $1 AND revision = $2",
        )
        .bind(expected.id)
        .bind(saved.revision)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(())
    }

    /// Revoke an exact public approval through the existing Core operation.
    ///
    /// # Errors
    /// Denies ungranted management, previously ended and unknown approvals.
    pub async fn revoke_public_rule(&self, token: &str, rule: &RuleRef) -> Result<(), RuleError> {
        let actor = self.rule_manager(token)?;
        let mut tx = self.pool.begin().await?;
        super::administration::revoke(&mut tx, &actor, rule).await?;
        tx.commit().await?;
        Ok(())
    }

    fn rule_manager(&self, token: &str) -> Result<CheckActor, RuleError> {
        let actor = self.check_actor(token).map_err(|_| RuleError::Forbidden)?;
        if !actor.can_manage_rules() {
            return Err(RuleError::Forbidden);
        }
        Ok(actor)
    }
}

/// Serialize revisions of one draft without a global editing lock.
async fn lock_revision(tx: &mut PgConnection, key: &str) -> Result<(), RuleError> {
    sqlx::query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))")
        .bind(key)
        .execute(tx)
        .await?;
    Ok(())
}

async fn draft<'e>(
    executor: impl sqlx::PgExecutor<'e>,
    id: Uuid,
    editor: &str,
) -> Result<SavedDraft, RuleError> {
    sqlx::query_as(
        "SELECT d.*, prior.revision AS replaces_revision, approved.revision AS approval_revision
         FROM rule_drafts d
         LEFT JOIN rule_bindings prior ON prior.rule_id = d.replaces_rule_id
         LEFT JOIN rule_bindings approved ON approved.rule_id = d.approval_id
         WHERE d.draft_id = $1 AND d.editor = $2 ORDER BY d.revision DESC LIMIT 1",
    )
    .bind(id)
    .bind(editor)
    .fetch_optional(executor)
    .await?
    .ok_or(RuleError::NotFound)
}

/// Reuse the immutable original artifact for a binding-only edit. The editor
/// compares the public excerpt so it need not read other declarations in that artifact.
async fn unchanged_source(
    tx: &mut PgConnection,
    previous: &RuleRef,
    proposal: &ProposedBinding,
    reviewed_source: &str,
) -> Result<Option<String>, RuleError> {
    let (declaration, explanation) = super::explanation::visible_rule(tx, previous).await?;
    if declaration != proposal.declaration || explanation.declaration != reviewed_source {
        return Ok(None);
    }
    Ok(Some(sqlx::query_scalar(
        "SELECT rule_source FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2 AND NOT private",
    )
    .bind(&previous.id)
    .bind(&previous.revision)
    .fetch_one(tx)
    .await?))
}

fn prepare_binding<'a>(
    source: &'a str,
    binding: &'a ProposedBinding,
) -> Result<PreparedApproval<'a>, RuleError> {
    PreparedApproval::new(
        source,
        &binding.declaration,
        &binding.source_id,
        &binding.basis,
        RuleApproval {
            mode: binding.mode,
            private: false,
            attestation_allowed: binding.attestation_allowed,
            empty_reference_allowed: binding.empty_reference_allowed,
            fact_supply_verified: binding.fact_supply_verified,
        },
    )
}
