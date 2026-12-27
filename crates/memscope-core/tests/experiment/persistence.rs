//! Verify immutable approval across two independently initialized PostgreSQL Journals.

use memscope_core::checks::CheckAdministration;
use memscope_core::experiments::{
    ArmPlan, BehaviorGoal, CheckPlan, ExperimentAdministration, ExperimentError, ExperimentPlan,
    VerificationOutcome,
};
use memscope_protocol::check::{
    ApproveRegisteredCheck, CheckMode, CheckPreset, CheckQuestion, ReferenceSource,
};
use memscope_protocol::finding::InvestigationStop as Stop;
use memscope_protocol::investigation::{InvestigationSettings, InvestigationTrigger};
use serde_json::json;
use sqlx::{AssertSqlSafe, ConnectOptions, PgPool};
use uuid::Uuid;

#[test]
fn only_isolated_patch_failures_can_start_a_revision() {
    assert!(Stop::permits_repair_revision(&[
        Stop::AnswerNotFixed,
        Stop::Regression
    ]));
    assert!(!Stop::permits_repair_revision(&[
        Stop::BaselineFailed,
        Stop::AnswerNotFixed
    ]));
    assert!(!Stop::permits_repair_revision(&[
        Stop::NormalTaskUseUnverified
    ]));
    assert!(!Stop::permits_repair_revision(&[]));
}

/// Register the same source names independently in both databases.
async fn arm(pool: &PgPool, url: &str, digest_byte: &str) -> ArmPlan {
    sqlx::query(
        "INSERT INTO journal_sources (kind, source_id)
         VALUES ('backend', 'backend'), ('execution', 'execution')",
    )
    .execute(pool)
    .await
    .unwrap();
    let owner = CheckAdministration::connect(url).await.unwrap();

    let mut checks = Vec::new();
    for (source, name, preset) in [
        ("backend", "State", CheckPreset::EffectiveState),
        ("execution", "Answer", CheckPreset::TaskBehavior),
    ] {
        let check = owner
            .approve_registered_check(ApproveRegisteredCheck {
                request_id: Uuid::new_v4(),
                name: name.to_owned(),
                preset,
                question: CheckQuestion::Preset,
                source_id: source.to_owned(),
                mode: CheckMode::Selected,
                private: true,
                attestation_allowed: true,
                empty_reference_allowed: false,
                fact_supply_verified: false,
                basis: Some("Controlled experiment approval".into()),
                investigation: InvestigationSettings {
                    question: None,
                    trigger: InvestigationTrigger::Manual,
                    initial_evidence: Vec::new(),
                },
                replaces: None,
            })
            .await
            .unwrap();
        let reference = owner
            .freeze_reference(
                &check,
                vec!["The approved task has an independent expectation.".into()],
                ReferenceSource::Attestation { note: None },
            )
            .await
            .unwrap();
        checks.push(CheckPlan { check, reference });
    }
    let [state, behavior] = checks.try_into().expect("state and behavior slots");
    ArmPlan {
        checkpoint_sha256: digest_byte.repeat(64),
        native_scope: "controlled-records".into(),
        task: json!({
            "request_id": Uuid::new_v4(),
            "payload": {"question": "Use this exact input."},
        })
        .as_object()
        .unwrap()
        .clone(),
        state,
        behavior,
        regression: None,
    }
}

#[sqlx::test]
#[ignore = "requires a disposable PostgreSQL server"]
async fn admits_identical_approved_inputs_and_retains_the_original_cut(control: PgPool) {
    // PostgreSQL identifiers cannot be bound. The only identifier here is generated from a UUID.
    let database = format!("experiment_{}", Uuid::new_v4().simple());
    sqlx::query(AssertSqlSafe(format!("CREATE DATABASE {database}")))
        .execute(&control)
        .await
        .unwrap();
    let control_options = control.connect_options();
    let treatment_options = control_options.as_ref().clone().database(&database);
    let treatment = PgPool::connect_with(treatment_options.clone())
        .await
        .unwrap();
    sqlx::migrate!().run(&treatment).await.unwrap();

    let control_url = control_options.to_url_lossy();
    let treatment_url = treatment_options.to_url_lossy();
    let plan = ExperimentPlan {
        id: Uuid::new_v4(),
        comparison_sha256: "a".repeat(64),
        baseline_sha256: "b".repeat(64),
        image_sha256: "c".repeat(64),
        behavior_goal: BehaviorGoal::Preservation,
        control: arm(&control, control_url.as_str(), "d").await,
        treatment: arm(&treatment, treatment_url.as_str(), "e").await,
    };
    let same_journal =
        ExperimentAdministration::connect(control_url.as_str(), control_url.as_str())
            .await
            .unwrap();
    assert!(matches!(
        same_journal.admit(plan.clone()).await,
        Err(ExperimentError::Invalid(_))
    ));

    let pair = ExperimentAdministration::connect(control_url.as_str(), treatment_url.as_str())
        .await
        .unwrap();
    let owner = CheckAdministration::connect(treatment_url.as_str())
        .await
        .unwrap();
    let mut conflicting_reference = plan.clone();
    conflicting_reference.treatment.state.reference = owner
        .freeze_reference(
            &plan.treatment.state.check,
            vec!["The approved task has an independent expectation.".into()],
            ReferenceSource::Attestation {
                note: Some("Different provenance".into()),
            },
        )
        .await
        .unwrap();
    assert!(matches!(
        pair.admit(conflicting_reference).await,
        Err(ExperimentError::Invalid(_))
    ));

    let retained = pair.admit(plan.clone()).await.unwrap();
    assert_ne!(retained.control.journal_id, retained.treatment.journal_id);
    sqlx::query("UPDATE journal_cursor SET position = 2")
        .execute(&control)
        .await
        .unwrap();
    assert_eq!(pair.admit(plan.clone()).await.unwrap(), retained);
    let mut different = plan;
    different.image_sha256 = "f".repeat(64);
    assert!(matches!(
        pair.admit(different).await,
        Err(ExperimentError::Conflict)
    ));

    drop(pair);
    drop(owner);
    treatment.close().await;
    sqlx::query(AssertSqlSafe(format!(
        "DROP DATABASE {database} WITH (FORCE)"
    )))
    .execute(&control)
    .await
    .unwrap();
    let report = ExperimentAdministration::read(control_url.as_str(), retained.plan.id)
        .await
        .unwrap();
    assert_eq!(report.admission, retained);
    assert!(report.control.is_none() && report.treatment.is_none());
    assert_eq!(report.outcome, VerificationOutcome::Inconclusive);
}
