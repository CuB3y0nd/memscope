//! Exercise the metered, bounded planning rounds without a live provider.

use memscope_core::Journal;
use memscope_core::experiments::{
    LocalExecutionStop, TaskReview, TaskReviewDecision, stop_execution,
};
use memscope_core::operations::{record_usage, reserve_turn, store_models, take_turn};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{FindingRef, InvestigationProgress};
use memscope_protocol::investigation::proposal::SubmitHypothesis;
use memscope_protocol::operations::AccountModel;
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};
use uuid::Uuid;

use super::{EXECUTION_SOURCE, INGEST, READ, SOURCE, append, sources};

/// Start from one confirmed public write. The suite also tests independent
/// evidence qualification separately through the actual Workbench and MCP.
async fn confirmed_write(pool: &PgPool, journal: &Journal) -> FindingRef {
    let check = journal
        .approve_registered_check(
            READ,
            serde_json::from_value(json!({
                "request_id":Uuid::new_v4(), "name":"Memory integrity", "source_id":SOURCE,
                "preset":"source_fidelity", "mode":"continuous", "question":{"kind":"preset"},
                "attestation_allowed":false, "empty_reference_allowed":false,
                "fact_supply_verified":false, "private":false,
                "investigation":{"trigger":"on_confirmed_violation","initial_evidence":["stored_memory"]}
            }))
            .unwrap(),
        )
        .await
        .unwrap();
    let subject = EventRef {
        source_id: SOURCE.into(),
        event_id: Uuid::new_v4().to_string(),
    };
    append(
        journal,
        INGEST,
        vec![json!({
            "event_id":subject.event_id, "operation_id":Uuid::new_v4(),
            "producer_id":Uuid::new_v4(), "producer_epoch":Uuid::new_v4(),
            "payload":{"kind":"mutation","change":"write","native_id":"birch",
                   "text":"Collection Birch is a display on Friday. It uses three pallets."}
        })],
    )
    .await;
    let id = Uuid::new_v4().to_string();
    let result = json!({
        "method":"independent_review", "method_version":1,
        "check_id":id, "check":check, "check_name":"Memory integrity", "subject":subject,
        "through":"1", "checked_at":"2026-12-22T00:00:00Z", "input":null,
        "outcome":"violated", "requirements":[false], "gaps":[]
    });
    let mut tx = pool.begin().await.unwrap();
    sqlx::query(
        "INSERT INTO check_registrations (registration_id, approval_id, source_id, event_id, selected_by)
         VALUES ($1,$2,$3,$4,'continuous')",
    )
    .bind(&id).bind(&check.id).bind(&subject.source_id).bind(&subject.event_id)
    .execute(&mut *tx).await.unwrap();
    sqlx::query(
        "INSERT INTO check_attempts (attempt_id, registration_id, through, recall_complete, result)
         VALUES ($1,$1,1,false,$2)",
    )
    .bind(&id)
    .bind(result)
    .execute(&mut *tx)
    .await
    .unwrap();
    let revision: i64 = sqlx::query_scalar(
        "INSERT INTO finding_revisions (finding_id, check_id) VALUES ($1, $1) RETURNING revision",
    )
    .bind(&id)
    .fetch_one(&mut *tx)
    .await
    .unwrap();
    tx.commit().await.unwrap();
    memscope_core::operations::enroll(pool.connect_options().to_url_lossy().as_str(), &check)
        .await
        .unwrap();
    FindingRef {
        id,
        revision: revision.to_string(),
    }
}

fn receipt(finding: &FindingRef, round: i16, kind: &str) -> Value {
    json!({
        "attempt_id":Uuid::new_v4(), "subject":{"kind":kind,"finding":finding,"round":round},
        "provider":"codex", "model":"gpt-6.1-terra","reasoning":"medium", "speed":"standard",
        "outcome":"pending", "elapsed_ms":"0"
    })
}

async fn complete(url: &str, budget: &str, mut receipt: Value) {
    let id = reserve_turn(
        url,
        budget,
        serde_json::from_value(receipt.clone()).unwrap(),
    )
    .await
    .unwrap();
    let dispatch = take_turn(url, id, "codex").await.unwrap();
    if let Some(scope) = dispatch.investigation {
        assert_eq!(i64::from(scope.round), receipt["subject"]["round"]);
    }
    assert!(take_turn(url, id, "codex").await.is_err());
    receipt["outcome"] = json!("completed");
    receipt["elapsed_ms"] = json!("1");
    receipt["charged_credits"] = json!("0.01");
    record_usage(url, serde_json::from_value(receipt).unwrap())
        .await
        .unwrap();
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn allows_one_revision_only_after_independent_rejection(pool: PgPool) {
    let url = pool.connect_options().to_url_lossy();
    let url = url.as_str();
    let mut capture = sources(SOURCE, EXECUTION_SOURCE);
    capture.backend_profile = Some(
        serde_json::from_str(include_str!(
            "../../../../examples/benchmark-agent/memory-profile.json"
        ))
        .unwrap(),
    );
    let journal = Journal::open(url, capture, READ.into()).await.unwrap();
    let finding = confirmed_write(&pool, &journal).await;
    store_models(
        url,
        &[AccountModel {
            model: "gpt-6.1-terra".into(),
            label: "Test catalog model".into(),
            efforts: vec!["medium".into()],
            default_effort: "medium".into(),
        }],
    )
    .await
    .unwrap();
    let mut budget = journal.operations(READ).await.unwrap().budget;
    budget.allow_credits = true;
    budget.credit_limit = "1".into();
    let budget = journal
        .set_budget(READ, budget)
        .await
        .unwrap()
        .budget
        .revision;

    let reserve_revision = || {
        reserve_turn(
            url,
            &budget,
            serde_json::from_value(receipt(&finding, 2, "investigation")).unwrap(),
        )
    };
    assert!(reserve_revision().await.is_err());
    let old = "How many pallets does Birch need?";
    let fixed = "What activity is scheduled for Birch?";
    let control = "What day is Birch scheduled?";
    for (round, task, accepted) in [(1, old, false), (2, fixed, true)] {
        complete(url, &budget, receipt(&finding, round, "investigation")).await;
        let mut session = journal
            .open_investigation(READ, finding.clone(), round)
            .await
            .unwrap();
        let context = session.initial().await.unwrap();
        if round == 1 {
            assert!(context.revision_feedback.is_none());
        } else {
            let feedback = context.revision_feedback.unwrap();
            assert_eq!(feedback.affected_task, old);
            assert_eq!(feedback.reason, "Ask about the collection mode.");
            let repeated = serde_json::from_value::<SubmitHypothesis>(json!({
                "hypothesis":"The write changed the activity.", "prediction":"Different activity.",
                "affected_task":old, "normal_task":control, "citations":[1]
            }))
            .unwrap();
            assert!(session.submit(repeated).await.is_err());
        }
        // Seed an edit to isolate task admission from full-text edit qualification.
        sqlx::query(
            "INSERT INTO finding_proposals (finding_revision, round, proposal, evidence)
             VALUES ($1::text::bigint, $2, $3, '[]')",
        )
        .bind(&finding.revision).bind(round)
        .bind(json!({
            "through":"1", "hypothesis":"Activity changed.", "affected_task":task, "normal_task":control,
            "prediction":"Different activity.", "replacement":"Collection Birch is a pickup on Friday.", "citations":[]
        }))
        .execute(&pool).await.unwrap();
        complete(url, &budget, receipt(&finding, round, "probe_review")).await;
        let judge = |affected: &str| {
            serde_json::from_value::<TaskReview>(json!({
                "finding":finding,"round":round,"affected_task":affected,"normal_task":control,
            "review":{"neutral":true,"independent_control":true,"supported":accepted,
                      "revisable":!accepted,
                      "basis":"Ask about the collection mode.","state_reference":"Pickup on Friday.",
                      "affected_expectation":"Pickup.","normal_expectation":"Friday."}
            }))
            .unwrap()
        };
        assert!(judge("Unreviewed question").record(url).await.is_err());
        let verdict = judge(task).record(url).await.unwrap();
        assert_eq!(
            verdict,
            if accepted {
                TaskReviewDecision::Accepted
            } else {
                TaskReviewDecision::Revise
            }
        );
    }
    assert!(reserve_revision().await.is_err());
    assert!(
        reserve_turn(
            url,
            &budget,
            serde_json::from_value(receipt(&finding, 3, "investigation")).unwrap()
        )
        .await
        .is_err()
    );
    let inbox = journal.findings(READ).await.unwrap().findings;
    assert_eq!(inbox.len(), 1);
    assert!(matches!(
        inbox[0].finding.investigation,
        Some(InvestigationProgress::AwaitingComparison)
    ));

    // Use the same qualified Finding and metered dispatch used by the worker.
    // Only the comparison outcome is supplied here, without a paid call.
    let experiment = Uuid::new_v4();
    sqlx::query(
        "INSERT INTO finding_experiment_attempts
         (finding_revision, round, execution, experiment_id, control_journal, treatment_journal, frozen)
         VALUES ($1::text::bigint,2,1,$2,$3,$4,$5)",
    )
    .bind(&finding.revision)
    .bind(experiment)
    .bind(Uuid::new_v4())
    .bind(Uuid::new_v4())
    .bind([0_u8; 32].as_slice())
    .execute(&pool)
    .await
    .unwrap();
    let mut first_review = receipt(&finding, 1, "verification");
    first_review["subject"]["experiment"] = json!(experiment);
    let mut second_review = receipt(&finding, 2, "verification");
    second_review["subject"]["experiment"] = json!(experiment);
    assert!(
        reserve_turn(
            url,
            &budget,
            serde_json::from_value(second_review.clone()).unwrap()
        )
        .await
        .is_err()
    );
    let mut foreign = first_review.clone();
    foreign["subject"]["experiment"] = json!(Uuid::new_v4());
    assert!(
        reserve_turn(url, &budget, serde_json::from_value(foreign).unwrap())
            .await
            .is_err()
    );
    complete(url, &budget, first_review).await;
    complete(url, &budget, second_review).await;
    assert!(
        stop_execution(url, &finding, experiment, LocalExecutionStop::Timeout)
            .await
            .is_err()
    );

    let evidence = json!({
        "original_memory":"Collection Birch is a display on Friday. It uses three pallets.",
        "replacement_memory":"Collection Birch is a pickup on Friday.",
        "affected":{"task":fixed,"original":"A display.","corrected":"A pickup on Friday, signed by the manager."},
        "normal":{"task":control,"original":"Friday.","corrected":"Friday."}
    });
    sqlx::query(
        "UPDATE finding_experiment_attempts
         SET stops=$3, evidence=$2, repair_feedback=$4, revisable=true WHERE experiment_id=$1",
    )
    .bind(experiment)
    .bind(evidence)
    .bind(json!(["answer_not_fixed"]))
    .bind(json!({
        "affected_task": fixed, "normal_task": control,
        "replacement": "Collection Birch is a pickup on Friday.",
        "affected_answer": "A pickup on Friday, signed by the manager.",
        "normal_answer": null, "reasons": ["answer_not_fixed"]
    }))
    .execute(&pool)
    .await
    .unwrap();
    complete(url, &budget, receipt(&finding, 3, "investigation")).await;
    let mut revision = journal
        .open_investigation(READ, finding.clone(), 3)
        .await
        .unwrap();
    let feedback = revision.initial().await.unwrap().repair_feedback.unwrap();
    assert_eq!(feedback.affected_task, fixed);
    assert_eq!(feedback.normal_task, control);
    assert!(
        feedback
            .affected_answer
            .unwrap()
            .contains("signed by the manager")
    );
    assert!(feedback.normal_answer.is_none());
    for (affected, replacement) in [
        (
            "Changed question",
            "Collection Birch remains a pickup on Friday.",
        ),
        (fixed, " Collection Birch is a pickup on Friday. "),
    ] {
        let request = serde_json::from_value::<SubmitHypothesis>(json!({
            "hypothesis":"The first edit still caused an unsupported answer.",
            "prediction":"The revised edit retains the approved collection status.",
            "affected_task":affected, "normal_task":control, "citations":[1],
            "replacement":replacement
        }))
        .unwrap();
        assert!(revision.submit(request).await.is_err());
    }
    let detail = journal
        .finding(READ, &finding.id, &finding.revision)
        .await
        .unwrap();
    assert_eq!(detail.repair_attempts.len(), 1);
    assert_eq!(detail.repair_attempts[0].experiment, experiment);
    assert!(detail.repair_attempts[0].evidence.is_none());
}
