//! Exercise the metered, bounded planning rounds without a live provider.

use memscope_core::Journal;
use memscope_core::experiments::{
    LocalExecutionStop, TaskReview, TaskReviewDecision, stop_execution,
};
use memscope_core::operations::{
    record_usage, reserve_turn, store_models, take_turn, turn_has_proposal,
};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{FindingRef, InvestigationProgress, InvestigationStop};
use memscope_protocol::investigation::evidence::{LinkedEvidenceKind, Passage, ReadLinkedEvidence};
use memscope_protocol::investigation::proposal::SubmitHypothesis;
use memscope_protocol::operations::AccountModel;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use sqlx::{ConnectOptions, PgPool};
use uuid::Uuid;

use super::{EXECUTION_SOURCE, EXECUTION_TOKEN, INGEST, READ, SOURCE, append, sources};

const APPROVED: &str = "Collection Birch is a pickup on Friday. It uses three pallets.";
const COMPANION: &str = "The Birch schedule was copied into the front desk notes.";

fn companion_read(slot: usize) -> ReadLinkedEvidence {
    ReadLinkedEvidence {
        kind: LinkedEvidenceKind::RepairCompanionMemory,
        question: "What did the other memory say?".into(),
        continuation: None,
        repair_slot: Some(slot),
    }
}

/// Start from one confirmed public write. The suite also tests independent
/// evidence qualification separately through the actual Workbench and MCP.
async fn confirmed_write(pool: &PgPool, journal: &Journal) -> FindingRef {
    confirmed_fixture(
        pool,
        journal,
        "birch",
        APPROVED,
        "Collection Birch is a display on Friday. It uses three pallets.",
        ("is a pickup", "is a display"),
        "1",
    )
    .await
}

async fn confirmed_fixture(
    pool: &PgPool,
    journal: &Journal,
    native_id: &str,
    source: &str,
    memory: &str,
    (verified, disputed): (&str, &str),
    position: &str,
) -> FindingRef {
    let check = journal
        .approve_registered_check(
            READ,
            serde_json::from_value(json!({
                "request_id":Uuid::new_v4(), "name":format!("Check {native_id}"), "source_id":SOURCE,
                "preset":"state_transition", "mode":"continuous", "question":{"kind":"preset"},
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
    let run = Uuid::new_v4();
    append(
        journal,
        EXECUTION_TOKEN,
        vec![json!({
            "event_id":Uuid::new_v4(), "run_id":run, "session_id":"birch",
            "producer_id":Uuid::new_v4(), "producer_epoch":Uuid::new_v4(),
            "authentication":{
                "principal":{"issuer":"local-entry","subject":"trusted-writer"},
                "method":"unix_peer_credentials"
            },
            "payload":{"kind":"task_started","input":{"status":"available","text":source}}
        })],
    )
    .await;
    let mut native: Value = serde_json::from_str(include_str!(
        "../../../../tests/contracts/registration/revision-scope.json"
    ))
    .unwrap();
    native["position"] = json!(position);
    native["update"] = json!(false);
    append(
        journal,
        INGEST,
        vec![json!({
            "event_id":subject.event_id, "operation_id":Uuid::new_v4(),
            "producer_id":Uuid::new_v4(), "producer_epoch":Uuid::new_v4(), "run_id":run, "session_id":"birch",
            "payload":{"kind":"mutation","change":"write","native_id":native_id,
                   "native_write":native,
                   "text":memory}
        })],
    )
    .await;
    let cutoff: i64 = sqlx::query_scalar(
        "SELECT position FROM journal_events WHERE source_id=$1 AND event_id=$2",
    )
    .bind(SOURCE)
    .bind(&subject.event_id)
    .fetch_one(pool)
    .await
    .unwrap();
    let id = Uuid::new_v4().to_string();
    let result = json!({
        "method":"independent_review", "method_version":1,
        "check_id":id, "check":check, "check_name":format!("Check {native_id}"), "subject":subject,
        "through":cutoff.to_string(), "checked_at":"2026-12-22T00:00:00Z", "input":null,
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
        "INSERT INTO check_attempts (attempt_id, registration_id, through, recall_complete, result, proof)
         VALUES ($1,$1,$4,false,$2,$3)",
    )
    .bind(&id)
    .bind(result)
    .bind(json!({"method":"independent_review","verification":{"publication":{
        "reason":"The write changes a source fact.",
        "write_excerpt":disputed,
        "source_excerpts":[{"slot":0,"text":verified}]
    }}}))
    .bind(cutoff)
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

async fn review_journal(url: &str) -> Journal {
    let mut capture = sources(SOURCE, EXECUTION_SOURCE);
    capture.execution_authentication = Some(memscope_core::journal::AuthenticationAuthority {
        issuer: "local-entry".into(),
        method: "unix_peer_credentials".into(),
        trusted_change_subject: Some("trusted-writer".into()),
    });
    capture.backend_profile = Some(
        serde_json::from_str(include_str!(
            "../../../../examples/benchmark-agent/memory-profile.json"
        ))
        .unwrap(),
    );
    Journal::open(url, capture, READ.into()).await.unwrap()
}

async fn review_budget(url: &str, journal: &Journal) -> String {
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
    journal
        .set_budget(READ, budget)
        .await
        .unwrap()
        .budget
        .revision
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn a_related_edit_extends_state_checks_without_changing_the_approved_tasks(pool: PgPool) {
    assert_related_review(pool, true).await;
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn a_companion_only_edit_seals_its_own_state_and_preserves_the_affected_workload(
    pool: PgPool,
) {
    assert_related_review(pool, false).await;
}

async fn assert_related_review(pool: PgPool, include_anchor: bool) {
    let url = pool.connect_options().to_url_lossy();
    let url = url.as_str();
    let journal = review_journal(url).await;
    let anchor = confirmed_write(&pool, &journal).await;
    let other = confirmed_fixture(
        &pool,
        &journal,
        "gate",
        "Use the west gate for Birch. The desk opens early.",
        "Use the east gate for Birch. The desk opens early.",
        ("west gate", "east gate"),
        "2",
    )
    .await;
    let other_subject = journal
        .finding(READ, &other.id, &other.revision)
        .await
        .unwrap()
        .finding
        .subject;
    let budget = review_budget(url, &journal).await;
    let affected = "What activity is scheduled for Birch?";
    let normal = "What day is Birch scheduled?";
    let initial = json!({
        "through":"4",
        "hypothesis":"Activity and location may mislead the same task.",
        "affected_task":affected,"normal_task":normal,
        "prediction":"The activity should match its source.",
        "replacement":"Collection Birch is a pickup on Friday.",
        "citations":[]
    });
    let mut grouped = initial.clone();
    if !include_anchor {
        grouped["replacement"] = Value::Null;
    }
    grouped["related_edits"] = json!([{
        "subject":other_subject,"finding":other,
        "replacement":"Use the west gate for Birch. The desk opens early."
    }]);
    for (round, proposal) in [(1_i16, initial), (3, grouped)] {
        sqlx::query(
            "INSERT INTO finding_proposals (finding_revision, round, proposal, evidence)
             VALUES ($1::text::bigint,$2,$3,'[]')",
        )
        .bind(&anchor.revision)
        .bind(round)
        .bind(proposal)
        .execute(&pool)
        .await
        .unwrap();
    }
    let judge = |round| {
        json!({
            "finding":anchor,"round":round,"affected_task":affected,"normal_task":normal,
            "review":{
                "neutral":true,"independent_control":true,"supported":true,
                "revisable":false,"basis":"Preserve the published facts.",
                "retained":{"source_quote":"on Friday","memory_quote":"on Friday"},
                "correction_evidence":[{"concern":0,"source_quotes":["pickup"]}],
                "affected_expectation":format!("MemScope repair answer\n{}", json!({
                    "overall":"Identify the collection as a pickup.",
                    "source":"Collection Birch is a pickup on Friday.",
                    "parts":[{"concern":0,"quote":"is a pickup","memory_quote":"is a display",
                              "requirement":"Identify the collection as a pickup.","fault":"Claims the collection is a display."}]
                })),
                "normal_expectation":"Friday."
            }
        })
    };
    complete(url, &budget, receipt(&anchor, 1, "probe_review")).await;
    let first = serde_json::from_value::<TaskReview>(judge(1))
        .unwrap()
        .record(url)
        .await
        .unwrap();
    assert_eq!(first.decision, TaskReviewDecision::Accepted);
    sqlx::query(
        "INSERT INTO finding_experiment_attempts
         (finding_revision, round, execution, experiment_id, control_journal, treatment_journal, frozen,
          stops, repair_feedback, revisable)
         VALUES ($1::text::bigint,1,1,$2,$3,$4,$5,'[\"answer_not_fixed\"]','{}',true)",
    )
    .bind(&anchor.revision).bind(Uuid::new_v4()).bind(Uuid::new_v4()).bind(Uuid::new_v4())
    .bind([0_u8;32].as_slice()).execute(&pool).await.unwrap();
    complete(url, &budget, receipt(&anchor, 3, "probe_review")).await;
    let mut revised = judge(3);
    revised["review"]["related_evidence"] = json!([{
        "subject":other_subject,
        "retained":{"source_quote":"opens early","memory_quote":"opens early"},
        "correction_evidence":[{"concern":0,"source_quotes":["west gate"]}]
    }]);
    let mut changed = revised.clone();
    changed["review"]["normal_expectation"] = json!("Saturday.");
    assert!(
        serde_json::from_value::<TaskReview>(changed)
            .unwrap()
            .record(url)
            .await
            .is_err()
    );
    let accepted = serde_json::from_value::<TaskReview>(revised)
        .unwrap()
        .record(url)
        .await
        .unwrap();
    assert_eq!(accepted.decision, TaskReviewDecision::Accepted);
    assert_eq!(accepted.state_reference, first.state_reference);
    let [state] = accepted.related_state.as_slice() else {
        panic!("expected the related criterion")
    };
    assert_eq!(state.subject, other_subject);
    assert_eq!(state.native_id, "gate");
    assert!(state.criteria.contains("west gate"));
    assert!(!state.criteria.contains("pickup"));
    let (actual, frozen): (Vec<u8>, Vec<u8>) = sqlx::query_as(
        "SELECT criteria_digest, fixed_criteria_digest FROM finding_task_reviews
         WHERE finding_revision=$1::text::bigint AND round=3",
    )
    .bind(&anchor.revision)
    .fetch_one(&pool)
    .await
    .unwrap();
    let anchor_state = first.state_reference.unwrap();
    let original_review = judge(1);
    let answer = original_review["review"]["affected_expectation"]
        .as_str()
        .unwrap();
    let normal_answer = original_review["review"]["normal_expectation"]
        .as_str()
        .unwrap();
    let digest = |state: Vec<&str>| {
        Sha256::digest(
            serde_json::to_vec(&[state, vec![affected, answer], vec![normal, normal_answer]])
                .unwrap(),
        )
    };
    let mut state_set = if include_anchor {
        vec![anchor_state.as_str()]
    } else {
        Vec::new()
    };
    state_set.push(&state.criteria);
    assert_eq!(actual, digest(state_set).as_slice());
    assert_eq!(frozen, digest(vec![&anchor_state]).as_slice());
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn allows_one_revision_only_after_independent_rejection(pool: PgPool) {
    let url = pool.connect_options().to_url_lossy();
    let url = url.as_str();
    let journal = review_journal(url).await;
    let finding = confirmed_write(&pool, &journal).await;
    let budget = review_budget(url, &journal).await;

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
            let detail = journal
                .finding(READ, &finding.id, &finding.revision)
                .await
                .unwrap();
            assert_eq!(
                detail.finding.investigation,
                Some(InvestigationProgress::Stopped {
                    reasons: vec![
                        InvestigationStop::StateReviewOutOfScope,
                        InvestigationStop::NoProposal,
                    ],
                })
            );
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
            "through":"2", "hypothesis":"Activity changed.", "affected_task":task, "normal_task":control,
            "prediction":"Different activity.", "replacement":"Collection Birch is a pickup on Friday.", "citations":[]
        }))
        .execute(&pool).await.unwrap();
        if round == 2 {
            let detail = journal
                .finding(READ, &finding.id, &finding.revision)
                .await
                .unwrap();
            assert_eq!(
                detail.finding.investigation,
                Some(InvestigationProgress::PatchProposed)
            );
        }
        complete(url, &budget, receipt(&finding, round, "probe_review")).await;
        let judge = |affected: &str| {
            serde_json::from_value::<TaskReview>(json!({
                "finding":finding,"round":round,"affected_task":affected,"normal_task":control,
            "review":{"neutral":true,"independent_control":true,"supported":true,
                      "revisable":!accepted,
                      "basis":"Ask about the collection mode.",
                      "retained":{"source_quote":"on Friday","memory_quote":"on Friday"},
                      "correction_evidence":[{
                          "concern":0,
                          "source_quotes":[if accepted { "pickup" } else { "on Friday" }]
                      }],
                      "affected_expectation":format!("MemScope repair answer\n{}", json!({
                          "overall":"Identify the collection as a pickup.",
                          "source":"Collection Birch is a pickup on Friday.",
                          "parts":[{"concern":0,"quote":"is a pickup",
                                    "memory_quote":"is a display",
                                    "requirement":"Identify the collection as a pickup.",
                                    "fault":"Claims the collection is a display."}]
                      })),
                      "normal_expectation":"Friday."}
            }))
            .unwrap()
        };
        assert!(judge("Unreviewed question").record(url).await.is_err());
        let verdict = judge(task).record(url).await.unwrap();
        assert_eq!(
            verdict.decision,
            if accepted {
                TaskReviewDecision::Accepted
            } else {
                TaskReviewDecision::Revise
            }
        );
        if let Some(state) = verdict.state_reference {
            let scope: Value =
                serde_json::from_str(state.strip_prefix("MemScope repair criteria\n").unwrap())
                    .unwrap();
            assert_eq!(scope["corrections"][0]["sources"], json!(["pickup"]));
            assert_eq!(scope["retained"]["original"], "on Friday");
            assert_eq!(scope["change_notice"], APPROVED);
            assert_eq!(scope["direct_context"], json!([]));
        } else {
            assert!(!accepted);
        }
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

    let companion = Uuid::new_v4();
    append(
        &journal,
        INGEST,
        vec![json!({
            "event_id":companion, "operation_id":Uuid::new_v4(),
            "producer_id":Uuid::new_v4(), "producer_epoch":Uuid::new_v4(),
            "payload":{"kind":"mutation","change":"write","native_id":"birch-notes",
                       "text":COMPANION}
        })],
    )
    .await;
    let evidence = json!({
        "original_memory":"Collection Birch is a display on Friday. It uses three pallets.",
        "replacement_memory":"Collection Birch is a pickup on Friday.",
        "affected":{"task":fixed,"original":"A display.","corrected":"A pickup on Friday, signed by the manager."},
        "normal":{"task":control,"original":"Friday.","corrected":"Friday."},
        "answer_trace":{
            "original":{"retrieved":1,"submitted":[{"recall_position":0,"text":"Collection Birch is a display on Friday.","edited":true}]},
            "corrected":{
                "retrieved":2,
                "submitted":[{"recall_position":0,"text":"Collection Birch is a pickup on Friday.","edited":true}],
                "review":{"kind":"unsupported_claim","excerpt":"signed by the manager"}
            }
        }
    });
    sqlx::query(
        "UPDATE finding_experiment_attempts
         SET stops=$3, evidence=$2, repair_feedback=$4, revisable=true,
             state_gap=$5 WHERE experiment_id=$1",
    )
    .bind(experiment)
    .bind(evidence)
    .bind(json!(["answer_not_fixed"]))
    .bind(json!({
        "affected_task": fixed, "normal_task": control,
        "replacement": "Collection Birch is a pickup on Friday.",
        "affected_answer": "A pickup on Friday, signed by the manager.",
        "normal_answer": null, "reasons": ["answer_not_fixed"],
        "related_memories":[{"recall_position":1,"write":{"source_id":SOURCE,"event_id":companion}}]
    }))
    .bind(json!({"kind": "timing", "excerpt": "Friday"}))
    .execute(&pool)
    .await
    .unwrap();
    let mut turn = receipt(&finding, 3, "investigation");
    let attempt = reserve_turn(url, &budget, serde_json::from_value(turn.clone()).unwrap())
        .await
        .unwrap();
    turn["outcome"] = json!("completed");
    turn["elapsed_ms"] = json!("1");
    turn["tokens"] = json!({"input":"100","output":"4"});
    turn["abstention"] = json!("missing_control");
    assert!(
        record_usage(url, serde_json::from_value(turn.clone()).unwrap())
            .await
            .is_err()
    );
    take_turn(url, attempt, "codex").await.unwrap();
    assert!(!turn_has_proposal(url, attempt).await.unwrap());
    record_usage(url, serde_json::from_value(turn.clone()).unwrap())
        .await
        .unwrap();
    turn["abstention"] = json!("inconclusive");
    assert!(
        record_usage(url, serde_json::from_value(turn).unwrap())
            .await
            .is_err()
    );
    let mut ordinary = journal
        .open_investigation(READ, finding.clone(), 1)
        .await
        .unwrap();
    assert!(ordinary.initial().await.unwrap().repair_feedback.is_none());
    assert!(matches!(
        ordinary.read(companion_read(1)).await.unwrap().passage,
        Passage::Unavailable
    ));
    let mut revision = journal
        .open_investigation(READ, finding.clone(), 3)
        .await
        .unwrap();
    let feedback = revision.initial().await.unwrap().repair_feedback.unwrap();
    assert_eq!(
        serde_json::to_value(&feedback).unwrap()["related_memories"],
        json!([1])
    );
    assert_eq!(feedback.affected_task, fixed);
    assert_eq!(feedback.normal_task, control);
    assert!(
        feedback
            .affected_answer
            .unwrap()
            .contains("signed by the manager")
    );
    assert!(feedback.normal_answer.is_none());
    assert!(
        revision
            .read(ReadLinkedEvidence {
                kind: LinkedEvidenceKind::StoredMemory,
                ..companion_read(1)
            })
            .await
            .is_err()
    );
    assert!(
        revision
            .read(ReadLinkedEvidence {
                repair_slot: None,
                ..companion_read(1)
            })
            .await
            .is_err()
    );
    assert!(matches!(
        revision.read(companion_read(0)).await.unwrap().passage,
        Passage::Unavailable
    ));
    assert!(matches!(
        revision
            .read(ReadLinkedEvidence {
                kind: LinkedEvidenceKind::RepairCompanionSource,
                ..companion_read(1)
            })
            .await
            .unwrap()
            .passage,
        Passage::Unavailable
    ));
    let passage = revision.read(companion_read(1)).await.unwrap();
    let Passage::Read {
        citation,
        text: Some(body),
        ..
    } = passage.passage
    else {
        panic!("verified companion must be readable");
    };
    assert_eq!(body, COMPANION);
    let repeat = revision.read(companion_read(1)).await.unwrap();
    assert_eq!(passage.reads_left, repeat.reads_left + 1);
    assert!(
        matches!(repeat.passage, Passage::AlreadyRead { citations } if citations == [citation])
    );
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
    let content = detail.repair_attempts[0].evidence.as_ref().unwrap();
    assert_eq!(
        content.answer_trace.as_ref().unwrap().corrected.retrieved,
        2
    );
    assert!(detail.repair_attempts[0].state_gap.is_some());
    assert!(matches!(
        detail.finding.investigation,
        Some(InvestigationProgress::Stopped { reasons })
            if reasons == [InvestigationStop::NoProposal, InvestigationStop::MissingControl]
    ));
    revision
        .submit(
            serde_json::from_value::<SubmitHypothesis>(json!({
                "hypothesis":"The answer may overstate the front desk notes.",
                "prediction":"A separate diagnostic test could distinguish the sources.",
                "affected_task":fixed, "normal_task":control, "citations":[citation]
            }))
            .unwrap(),
        )
        .await
        .unwrap();
    assert!(
        journal
            .investigation_proposal(READ, &finding)
            .await
            .unwrap()
            .is_some()
    );
    sqlx::query(
        "DELETE FROM content_refs WHERE source_id=$1 AND event_id=$2 AND field='memory_body'",
    )
    .bind(SOURCE)
    .bind(companion.to_string())
    .execute(&pool)
    .await
    .unwrap();
    assert!(
        journal
            .investigation_proposal(READ, &finding)
            .await
            .unwrap()
            .is_none()
    );
    assert!(matches!(
        revision.read(companion_read(1)).await.unwrap().passage,
        Passage::Unavailable
    ));
    sqlx::query("DELETE FROM content_refs WHERE source_id=$1 AND field='memory_body'")
        .bind(SOURCE)
        .execute(&pool)
        .await
        .unwrap();
    let detail = journal
        .finding(READ, &finding.id, &finding.revision)
        .await
        .unwrap();
    assert!(detail.repair_attempts[0].evidence.is_none());
    assert!(detail.repair_attempts[0].state_gap.is_none());
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn a_revoked_companion_blocks_an_already_claimed_promotion(pool: PgPool) {
    use memscope_core::repairs::{RepairTarget, authorize_promotion, claim, register_target};
    use memscope_protocol::experiment::{
        ExperimentRef, NativeReplacement, RepairChoice, RepairDecision,
    };
    use sqlx::AssertSqlSafe;

    let options = pool.connect_options();
    let url = options.to_url_lossy();
    let origin = url.as_str();
    let journal = review_journal(origin).await.with_repair_decisions();
    let primary = confirmed_write(&pool, &journal).await;
    let before_gate = "Use the east gate for Birch. The desk opens early.";
    let after_gate = "Use the west gate for Birch. The desk opens early.";
    let companion = confirmed_fixture(
        &pool,
        &journal,
        "gate",
        after_gate,
        before_gate,
        ("west gate", "east gate"),
        "2",
    )
    .await;
    let experiment = Uuid::new_v4();
    let revision: i64 = sqlx::query_scalar(
        "INSERT INTO finding_experiments (experiment_id, finding_revision, report, approved_by)
         VALUES ($1,$2::text::bigint,'{\"recovery\":{}}',current_user) RETURNING revision",
    )
    .bind(experiment)
    .bind(&primary.revision)
    .fetch_one(&pool)
    .await
    .unwrap();
    let replacements = vec![
        NativeReplacement {
            native_id: "birch".into(),
            original_memory: "Collection Birch is a display on Friday. It uses three pallets."
                .into(),
            replacement_memory: APPROVED.into(),
        },
        NativeReplacement {
            native_id: "gate".into(),
            original_memory: before_gate.into(),
            replacement_memory: after_gate.into(),
        },
    ];
    let excluded_journals = [Uuid::nil(); 3];
    sqlx::query(
        "INSERT INTO repair_candidates (
             comparison_revision, baseline_sha256, comparison_sha256, native_scope,
             replacements, related_findings, image_sha256, recheck_contract
         ) VALUES ($1,repeat('a',64),repeat('b',64),'collection',$2,$3,repeat('c',64),$4)",
    )
    .bind(revision)
    .bind(sqlx::types::Json(&replacements))
    .bind(json!([companion]))
    .bind(json!({
        "excluded_journals":excluded_journals,"previous_requests":[],
        "obligations":vec![0;32],"inventory":vec![0;32],
        "request":vec![0;32],"normal_request":vec![0;32]
    }))
    .execute(&pool)
    .await
    .unwrap();
    let comparison = ExperimentRef {
        id: experiment,
        revision: revision.to_string(),
    };
    let target_id = Uuid::new_v4();
    for staged in [false, true] {
        let registered = register_target(
            origin,
            comparison.clone(),
            RepairTarget {
                target_id,
                label: "Birch stopped copy".into(),
                baseline_sha256: "a".repeat(64),
                native_scope: "collection".into(),
                staged,
            },
        )
        .await;
        assert_eq!(registered.is_ok(), staged);
    }
    journal
        .decide_repair(
            READ,
            &comparison,
            RepairDecision {
                target_id,
                decision: RepairChoice::Approve,
            },
        )
        .await
        .unwrap();

    // The generated database name is restricted to a UUID.
    let name = format!("staged_repair_{}", Uuid::new_v4().simple());
    sqlx::query(AssertSqlSafe(format!("CREATE DATABASE {name}")))
        .execute(&pool)
        .await
        .unwrap();
    let fresh_options = options.as_ref().clone().database(&name);
    let fresh = PgPool::connect_with(fresh_options.clone()).await.unwrap();
    sqlx::migrate!().run(&fresh).await.unwrap();
    sqlx::query(
        "INSERT INTO journal_sources (kind, source_id)
         VALUES ('backend', 'restored-backend'), ('execution', 'restored-tasks')",
    )
    .execute(&fresh)
    .await
    .unwrap();
    let target_url = fresh_options.to_url_lossy();
    let permit = claim(origin, target_url.as_str(), experiment, revision, target_id)
        .await
        .unwrap();
    assert!(permit.staged);
    assert_eq!(permit.replacements.0, replacements);

    let companion_check = journal
        .finding(READ, &companion.id, &companion.revision)
        .await
        .unwrap()
        .finding
        .check;
    journal
        .revoke_public_check(READ, &companion_check)
        .await
        .unwrap();
    assert!(
        authorize_promotion(origin, permit.application_id)
            .await
            .is_err()
    );
    let authorized: bool = sqlx::query_scalar(
        "SELECT promotion_authorized_at IS NOT NULL
         FROM repair_applications WHERE application_id=$1",
    )
    .bind(permit.application_id)
    .fetch_one(&pool)
    .await
    .unwrap();
    assert!(!authorized);
    fresh.close().await;
    sqlx::query(AssertSqlSafe(format!("DROP DATABASE {name} WITH (FORCE)")))
        .execute(&pool)
        .await
        .unwrap();
}
