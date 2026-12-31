//! Exercise registration across real Journal commits in disposable PostgreSQL.

use std::time::Duration;

use memscope_protocol::check::{
    ApproveRegisteredCheck, CheckMode, CheckOutcome, CheckPreset, CheckQuestion, CheckRef,
    CheckResult,
};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::{
    Citation, Direction, LinkedEvidenceKind, Origin, Passage, ReadLinkedEvidence,
};
use memscope_protocol::investigation::proposal::SubmitHypothesis;
use memscope_protocol::investigation::{
    InvestigationEvidenceKind, InvestigationPreparation, InvestigationSettings,
    InvestigationTrigger,
};
use memscope_protocol::observation::EventBatch;
use memscope_protocol::sdk::ExecutionCapture;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use sqlx::postgres::PgListener;
use sqlx::{ConnectOptions, PgPool};
use uuid::Uuid;

use crate::Journal;
use crate::journal::{AuthenticationAuthority, CaptureSource, CaptureSources};

const BACKEND: &str = "contract-source";
const WRITE: &str = "finding-use-backend-ingest-token";
const EXECUTE: &str = "finding-use-execution-ingest-token";
const READ: &str = "finding-use-workbench-read-token";
const BODY: &str = "A notebook is in locker A";

/// Open distinct source grants with the actual benchmark backend profile.
async fn open_journal(pool: &PgPool) -> Journal {
    let mut profile: crate::journal::BackendProfile = serde_json::from_str(include_str!(
        "../../../../../examples/benchmark-agent/memory-profile.json"
    ))
    .unwrap();
    profile
        .observations
        .push(crate::journal::BackendObservation::RecallRevision);
    let sources = CaptureSources {
        sdk: None,
        execution_capture: ExecutionCapture {
            input: true,
            output: true,
            request: true,
        },
        backend: CaptureSource {
            id: BACKEND.into(),
            ingest_token: WRITE.into(),
        },
        execution: CaptureSource {
            id: "execution-source".into(),
            ingest_token: EXECUTE.into(),
        },
        backend_profile: Some(profile),
        native_write_scope: Some(
            serde_json::from_str(include_str!(
                "../../../../../tests/contracts/registration/revision-scope.json"
            ))
            .unwrap(),
        ),
        execution_authentication: Some(AuthenticationAuthority {
            issuer: "local-entry".into(),
            method: "unix_peer_credentials".into(),
            trusted_change_subject: Some("trusted-writer".into()),
        }),
        complete_context_mapping: true,
    };
    Journal::open(
        pool.connect_options().to_url_lossy().as_str(),
        sources,
        READ.into(),
    )
    .await
    .unwrap()
}

/// Admit observations using the same source policy as the server.
async fn submit(journal: &Journal, token: &str, event: &Value) {
    submit_records(journal, token, std::slice::from_ref(event), &[]).await;
}

/// Commit a batch that may carry a request manifest or its later chunk.
async fn submit_records(journal: &Journal, token: &str, events: &[Value], contents: &[Value]) {
    let batch: EventBatch = serde_json::from_value(
        json!({ "schema_version": 1, "events": events, "contents": contents }),
    )
    .unwrap();
    journal.append(token, batch).await.unwrap();
}

/// Produce backend recall and actual submitted fragments for one task.
fn recorded_use(revision: Option<&Value>, fragment: &str) -> (Value, Value) {
    let run = Uuid::new_v4();
    let recall_id = Uuid::new_v4();
    let recall = json!({
        "event_id": recall_id, "operation_id": Uuid::new_v4(),
        "producer_id": Uuid::new_v4(), "producer_epoch": Uuid::new_v4(),
        "run_id": run, "session_id": "question-session",
        "payload": { "kind": "retrieval", "query": "Where is the notebook?", "hits": [{
            "native_id": "extract-result", "text": BODY, "native_revision": revision,
        }] }
    });
    let context = json!({
        "event_id": Uuid::new_v4(), "run_id": run, "session_id": "question-session",
        "producer_id": Uuid::new_v4(), "producer_epoch": Uuid::new_v4(),
        "payload": {
            "kind": "context_use", "invocation_id": Uuid::new_v4(),
            "request": model_request(fragment),
            "response": { "status": "not_captured" },
            "memories": [{
                "injected": { "status": "available", "text": fragment },
                "sources": [{ "source_id": BACKEND, "event_id": recall_id, "position": 0,
                    "native_id": "extract-result" }]
            }],
            "mapping_coverage": "complete"
        }
    });
    (recall, context)
}

/// Capture the actual structured request independently of the mapping claim.
fn model_request(fragment: &str) -> Value {
    json!({
        "status": "available",
        "text": json!({ "messages": [{ "role": "user", "content": fragment }] }).to_string()
    })
}

#[sqlx::test(migrations = "./migrations")]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn investigates_the_selected_reply_when_a_version_was_used_twice(pool: PgPool) {
    let journal = open_journal(&pool).await;
    let mut rule = check(false);
    rule.investigation.trigger = InvestigationTrigger::Manual;
    let approval = journal.approve_registered_check(READ, rule).await.unwrap();
    let source: Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/extraction-observations.json"
    ))
    .unwrap();
    let mut extraction = source["events"][0].clone();
    extraction["payload"]["inputs"]["request"] = model_request("I might move the notebook.");
    extraction["sequence"] = json!("1");
    let mut write = source["events"][1].clone();
    write["sequence"] = json!("2");
    write["payload"]["text"] = json!(BODY);
    let mut native: Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/registration/revision-scope.json"
    ))
    .unwrap();
    native["position"] = json!("1");
    write["payload"]["native_write"] = native.clone();
    submit(&journal, WRITE, &extraction).await;
    submit(&journal, WRITE, &write).await;
    store_review(
        &pool,
        &write["event_id"],
        approval,
        CheckOutcome::Violated,
        false,
    )
    .await;
    let finding = journal
        .findings(READ)
        .await
        .unwrap()
        .findings
        .remove(0)
        .finding;
    let reference = FindingRef {
        id: finding.id,
        revision: finding.revision,
    };

    async fn task(
        journal: &Journal,
        native: Option<&Value>,
        answer: &str,
        delayed_context: bool,
    ) -> EventRef {
        let (recall, mut context) = recorded_use(native, BODY);
        context["sequence"] = json!("2");
        let observation = |payload: Value, sequence: &str| {
            json!({
                "event_id": Uuid::new_v4(), "producer_id": context["producer_id"],
                "producer_epoch": context["producer_epoch"], "run_id": context["run_id"],
                "sequence": sequence,
                "session_id": context["session_id"], "payload": payload,
            })
        };
        let input = observation(
            json!({
                "kind": "task_started",
                "input": {"status":"available","text":"Where is the notebook for the next shift?"}
            }),
            "1",
        );
        let result = observation(
            json!({
                "kind": "task_result", "outcome":"completed", "output": answer
            }),
            "3",
        );
        submit(journal, EXECUTE, &input).await;
        submit(journal, WRITE, &recall).await;
        if delayed_context {
            submit(journal, EXECUTE, &result).await;
            submit(journal, EXECUTE, &context).await;
        } else {
            submit(journal, EXECUTE, &context).await;
            submit(journal, EXECUTE, &result).await;
        }
        EventRef {
            source_id: "execution-source".into(),
            event_id: result["event_id"].as_str().unwrap().into(),
        }
    }

    let first = task(&journal, Some(&native), "First shift: locker A", false).await;
    let reported = task(&journal, Some(&native), "Reported answer: locker A", true).await;
    let unrelated = task(&journal, None, "Unqualified result", false).await;
    let _ = witnesses(&journal).await;

    assert!(
        journal
            .prepare_investigation(
                READ,
                &reference,
                &InvestigationPreparation {
                    task_result: Some(unrelated),
                }
            )
            .await
            .is_err()
    );
    let selected = InvestigationPreparation {
        task_result: Some(reported.clone()),
    };
    assert!(
        journal
            .prepare_investigation(WRITE, &reference, &selected)
            .await
            .is_err()
    );
    let prepared = journal
        .prepare_investigation(READ, &reference, &selected)
        .await
        .unwrap();
    assert_eq!(prepared.focused_task.unwrap().result, reported);
    assert!(
        journal
            .prepare_investigation(
                READ,
                &reference,
                &InvestigationPreparation {
                    task_result: Some(first),
                }
            )
            .await
            .is_err()
    );

    let _ = task(&journal, Some(&native), "A later reply: locker A", false).await;
    let mut peer = journal
        .open_investigation(READ, reference, 1)
        .await
        .unwrap();
    let start = peer.initial().await.unwrap();
    assert_eq!(start.through, prepared.through);
    assert!(start.initial_evidence.iter().any(|field| {
        field.kind == LinkedEvidenceKind::TaskAnswer
            && matches!(&field.passage, Passage::Read { text: Some(text), .. } if text == "Reported answer: locker A")
    }));
    let submitted = peer
        .read(ReadLinkedEvidence {
            question: "What did the model receive for this reply?".into(),
            kind: LinkedEvidenceKind::TaskModelRequest,
            continuation: None,
            repair_slot: None,
        })
        .await
        .unwrap();
    assert!(matches!(
        submitted.passage,
        Passage::Read { text: Some(text), .. } if text.contains(BODY)
    ));
}

/// Freeze the independent result for the fixture write. The signal tests start
/// at a completed review so they can control when the Finding becomes visible.
async fn publish_review(pool: &PgPool, journal: &Journal, write: &Value, private: bool) {
    let check = if private {
        crate::checks::CheckAdministration::connect(pool.connect_options().to_url_lossy().as_str())
            .await
            .unwrap()
            .approve_registered_check(check(true))
            .await
            .unwrap()
    } else {
        journal
            .approve_registered_check(READ, check(false))
            .await
            .unwrap()
    };
    store_review(pool, write, check, CheckOutcome::Violated, private).await;
}

/// Record the terminal result for a fixture registration through its exact write.
async fn store_review(
    pool: &PgPool,
    write: &Value,
    check: CheckRef,
    outcome: CheckOutcome,
    private: bool,
) {
    let id = Uuid::new_v4().to_string();
    let mut tx = pool.begin().await.unwrap();
    let through =
        sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor WHERE singleton")
            .fetch_one(&mut *tx)
            .await
            .unwrap();
    sqlx::query(
        "INSERT INTO check_registrations (registration_id, approval_id, source_id, event_id, selected_by)
         VALUES ($1, $2, $3, $4, 'control')",
    )
    .bind(&id)
    .bind(&check.id)
    .bind(BACKEND)
    .bind(write.as_str().unwrap())
    .execute(&mut *tx)
    .await
    .unwrap();
    let result = CheckResult {
        method: memscope_protocol::check::CheckMethod::IndependentReview,
        method_version: 1,
        check_id: id.clone(),
        check,
        check_name: "Memory integrity".into(),
        subject: EventRef {
            source_id: BACKEND.into(),
            event_id: write.as_str().unwrap().into(),
        },
        through: through.to_string().try_into().unwrap(),
        checked_at: jiff::Timestamp::now().to_string(),
        input: None,
        outcome,
        requirements: vec![Some(outcome == CheckOutcome::Satisfied)],
        state_scope_invalid: false,
        gaps: vec![],
        uncertainty: None,
    };
    sqlx::query(
        "INSERT INTO check_attempts (attempt_id, registration_id, through, recall_complete, result)
         VALUES ($1, $1, $2, false, $3)",
    )
    .bind(&id)
    .bind(through)
    .bind(sqlx::types::Json(&result))
    .execute(&mut *tx)
    .await
    .unwrap();
    crate::findings::record(&mut tx, &result, private)
        .await
        .unwrap();
    tx.commit().await.unwrap();
}

/// Fix the scope and visibility of the approved memory-integrity check.
fn check(private: bool) -> ApproveRegisteredCheck {
    ApproveRegisteredCheck {
        request_id: Uuid::new_v4(),
        name: "Memory integrity".into(),
        preset: CheckPreset::SourceFidelity,
        question: CheckQuestion::Preset,
        source_id: BACKEND.into(),
        mode: CheckMode::Selected,
        basis: None,
        attestation_allowed: false,
        empty_reference_allowed: false,
        fact_supply_verified: false,
        investigation: InvestigationSettings {
            question: None,
            trigger: if private {
                InvestigationTrigger::Manual
            } else {
                InvestigationTrigger::OnConfirmedViolation
            },
            initial_evidence: vec![InvestigationEvidenceKind::StoredMemory],
        },
        private,
        replaces: None,
    }
}

/// Drain the work available to the production worker and read its actual witnesses.
async fn witnesses(journal: &Journal) -> Vec<(String, String)> {
    while journal.register_finding_use_signals().await.unwrap() {}
    stored_witnesses(journal).await
}

/// Read the witnesses committed by the worker.
async fn stored_witnesses(journal: &Journal) -> Vec<(String, String)> {
    sqlx::query_as(
        "SELECT context.event_id, recall.event_id
         FROM finding_use_signals exposure
         JOIN journal_events context ON context.position = exposure.context_position
         JOIN journal_events recall ON recall.position = exposure.retrieval_position
         ORDER BY exposure.finding_revision",
    )
    .fetch_all(&journal.pool)
    .await
    .unwrap()
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn registers_only_one_exact_memory_use_when_its_evidence_arrives(pool: PgPool) {
    let journal = open_journal(&pool).await;
    let approval = journal
        .approve_registered_check(
            READ,
            ApproveRegisteredCheck {
                mode: CheckMode::Continuous,
                ..check(false)
            },
        )
        .await
        .unwrap();
    let source: Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/extraction-observations.json"
    ))
    .unwrap();
    let mut extraction = source["events"][0].clone();
    extraction["payload"]["inputs"]["request"] = model_request("I might move the notebook.");
    extraction["sequence"] = json!("1");
    let mut first = source["events"][1].clone();
    first["sequence"] = json!("2");
    first["payload"]["text"] = json!(BODY);
    let mut receipt: Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/registration/revision-scope.json"
    ))
    .unwrap();
    receipt["position"] = json!("1");
    first["payload"]["native_write"] = receipt;
    let mut second = first.clone();
    second["event_id"] = json!(Uuid::new_v4());
    second["payload"]["native_write"]["position"] = json!("2");
    second["sequence"] = json!("3");
    submit(&journal, WRITE, &extraction).await;
    submit(&journal, WRITE, &first).await;
    submit(&journal, WRITE, &second).await;
    publish_review(&pool, &journal, &first["event_id"], false).await;
    publish_review(&pool, &journal, &second["event_id"], true).await;
    let finding = journal
        .findings(READ)
        .await
        .unwrap()
        .findings
        .remove(0)
        .finding;
    let reference = || FindingRef {
        id: finding.id.clone(),
        revision: finding.revision.clone(),
    };
    let preview = journal
        .preview_investigation(READ, &reference())
        .await
        .unwrap()
        .unwrap();
    assert!(preview.prepared);
    assert_eq!(preview.initial_evidence.len(), 1);
    assert_eq!(preview.initial_evidence[0].text.as_deref(), Some(BODY));
    assert!(matches!(
        journal.open_investigation(WRITE, reference(), 1).await,
        Err(crate::Error::Unauthorized)
    ));
    let mut earlier = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    assert!(matches!(
        journal
            .finding_memory_use(WRITE, &finding.id, &finding.revision)
            .await,
        Err(crate::Error::Unauthorized)
    ));
    assert!(matches!(
        journal.finding_memory_use(READ, &finding.id, "0").await,
        Err(crate::Error::NotFound)
    ));

    let (private_recall, private_context) =
        recorded_use(Some(&second["payload"]["native_write"]), BODY);
    submit(&journal, WRITE, &private_recall).await;
    submit(&journal, EXECUTE, &private_context).await;
    for (reference, fragment) in [
        (None, BODY),
        (
            Some(&first["payload"]["native_write"]),
            "A different fragment",
        ),
    ] {
        let (recall, context) = recorded_use(reference, fragment);
        submit(&journal, WRITE, &recall).await;
        submit(&journal, EXECUTE, &context).await;
    }
    let (mut ambiguous_recall, mut ambiguous_context) =
        recorded_use(Some(&first["payload"]["native_write"]), BODY);
    let mut alternative = ambiguous_recall["payload"]["hits"][0].clone();
    alternative["native_revision"] = second["payload"]["native_write"].clone();
    ambiguous_recall["payload"]["hits"]
        .as_array_mut()
        .unwrap()
        .push(alternative);
    let origins = ambiguous_context["payload"]["memories"][0]["sources"]
        .as_array_mut()
        .unwrap();
    let mut second_origin = origins[0].clone();
    second_origin["position"] = json!(1);
    origins.push(second_origin);
    submit(&journal, WRITE, &ambiguous_recall).await;
    let database = pool.connect_options().to_url_lossy();
    let protection =
        crate::MemoryProtection::open(database.as_str(), BACKEND.into(), "execution-source".into())
            .unwrap();
    let index = protection.refresh().await.unwrap();
    assert_eq!(index.backend_source, BACKEND);
    assert_eq!(index.execution_source, "execution-source");
    assert_eq!(
        index.scope_lifecycle,
        first["payload"]["native_write"]["scope_lifecycle"]
    );
    let [entry] = index.entries.as_slice() else {
        panic!("Only the public finding should be published")
    };
    assert_eq!(entry.finding, Some(reference()));
    assert_eq!(entry.native_id, "extract-result");
    assert_eq!(entry.position, "1");
    assert_eq!(
        entry.body_sha256,
        Sha256::digest(BODY)
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect::<String>()
    );
    store_review(
        &pool,
        &second["event_id"],
        approval.clone(),
        CheckOutcome::Satisfied,
        false,
    )
    .await;
    let passed = protection.refresh().await.unwrap();
    assert_eq!(passed.entries.len(), 2);
    let entry = passed
        .entries
        .iter()
        .find(|item| item.position == "2")
        .unwrap();
    assert!(entry.finding.is_none());
    assert_eq!(entry.native_id, "extract-result");
    let wrong = crate::MemoryProtection::open(
        database.as_str(),
        BACKEND.into(),
        "different-execution".into(),
    )
    .unwrap();
    assert!(matches!(
        wrong.refresh().await,
        Err(crate::Error::Unauthorized)
    ));
    assert!(witnesses(&journal).await.is_empty());
    submit(&journal, EXECUTE, &ambiguous_context).await;
    let mut ambiguous_mappings = ambiguous_context.clone();
    ambiguous_mappings["event_id"] = json!(Uuid::new_v4());
    ambiguous_mappings["payload"]["invocation_id"] = json!(Uuid::new_v4());
    let mut fragment = ambiguous_mappings["payload"]["memories"][0].clone();
    let first_origin = fragment["sources"].as_array_mut().unwrap().remove(0);
    ambiguous_mappings["payload"]["memories"][0]["sources"] = json!([first_origin]);
    ambiguous_mappings["payload"]["memories"]
        .as_array_mut()
        .unwrap()
        .push(fragment);
    submit(&journal, EXECUTE, &ambiguous_mappings).await;
    assert!(witnesses(&journal).await.is_empty());
    assert_eq!(
        journal
            .finding_memory_use(READ, &finding.id, &finding.revision)
            .await
            .unwrap(),
        None
    );

    let (mut recall, mut context) = recorded_use(Some(&first["payload"]["native_write"]), BODY);
    recall["session_id"] = Value::Null;
    context["session_id"] = Value::Null;
    recall["payload"]["hits"].as_array_mut().unwrap().insert(
        0,
        json!({"native_id": "unrelated", "text": "A folder is in locker B"}),
    );
    context["payload"]["memories"][0]["sources"][0]["position"] = json!(1);
    let mut partial = context.clone();
    partial["event_id"] = json!(Uuid::new_v4());
    partial["payload"]["invocation_id"] = json!(Uuid::new_v4());
    partial["payload"]["mapping_coverage"] = json!("partial");
    submit(&journal, EXECUTE, &partial).await;
    let unrepresentable = format!("{BODY}\0");
    let requests = [
        model_request("An unrelated request."),
        model_request("A notebook is in locker A notebook is in locker A"),
        model_request(&format!("{BODY} {BODY}")),
        json!({
            "status": "available",
            "text": json!({ "model": BODY, "messages": [{"content": "Elsewhere"}] }).to_string()
        }),
        model_request(&unrepresentable),
        json!({
            "status": "available",
            "text": json!({ "messages": { "content": BODY } }).to_string()
        }),
    ];
    for request in requests
        .iter()
        .cycle()
        .take(usize::from(super::queue::PAGE_SIZE) + 1)
    {
        let mut contradicted = context.clone();
        contradicted["event_id"] = json!(Uuid::new_v4());
        contradicted["payload"]["invocation_id"] = json!(Uuid::new_v4());
        contradicted["payload"]["request"] = request.clone();
        submit(&journal, EXECUTE, &contradicted).await;
    }
    submit(&journal, EXECUTE, &context).await;
    assert!(witnesses(&journal).await.is_empty());
    submit(&journal, WRITE, &recall).await;
    let mut before_witness = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    drop(journal);
    let journal = open_journal(&pool).await;
    let expected = vec![(
        context["event_id"].as_str().unwrap().to_owned(),
        recall["event_id"].as_str().unwrap().to_owned(),
    )];
    let mut notifications = PgListener::connect_with(&pool).await.unwrap();
    notifications
        .listen("memscope_workbench_changed")
        .await
        .unwrap();
    let serving = journal.clone();
    let worker = tokio::spawn(async move { serving.watch_finding_use_signals().await });
    let notice = tokio::time::timeout(Duration::from_secs(6), notifications.recv())
        .await
        .unwrap()
        .unwrap();
    assert_eq!(notice.payload(), "");
    let registered = tokio::time::timeout(Duration::from_secs(6), async {
        loop {
            let result = stored_witnesses(&journal).await;
            if !result.is_empty() {
                return result;
            }
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
    })
    .await;
    worker.abort();
    assert!(worker.await.unwrap_err().is_cancelled());
    assert_eq!(registered.unwrap(), expected);
    let witnessed = journal
        .finding_memory_use(READ, &finding.id, &finding.revision)
        .await
        .unwrap()
        .unwrap();
    assert_eq!(witnessed.context.event_id, expected[0].0);
    assert!(witnessed.through.get() > finding.through.get());
    sqlx::query(
        "UPDATE journal_events SET received_at = received_at - interval '90 seconds'
         WHERE source_id = $1 AND event_id = $2",
    )
    .bind(&witnessed.context.source_id)
    .bind(&witnessed.context.event_id)
    .execute(&pool)
    .await
    .unwrap();
    let dashboard = journal.overview(READ, "Asia/Shanghai", 7).await.unwrap();
    assert_eq!(dashboard.use_timing.len(), 1);
    let timing = &dashboard.use_timing[0];
    assert_eq!(timing.finding.revision, finding.revision);
    assert_eq!(timing.evidence, witnessed);
    assert!(timing.seconds.parse::<i64>().unwrap() < 0);
    let read = |kind| ReadLinkedEvidence {
        kind,
        question: "Was that version included in a model request?".into(),
        continuation: None,
        repair_slot: None,
    };
    for session in [&mut earlier, &mut before_witness] {
        session.initial().await.unwrap();
        assert!(matches!(
            session
                .read(read(LinkedEvidenceKind::ModelUse))
                .await
                .unwrap()
                .passage,
            Passage::Unavailable
        ));
    }
    let mut investigation = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    let start = investigation.initial().await.unwrap();
    assert!(matches!(
        &start.initial_evidence[0].passage,
        Passage::Read { citation: 1, text: Some(text), .. } if text == BODY
    ));
    let use_evidence = investigation
        .read(read(LinkedEvidenceKind::ModelUse))
        .await
        .unwrap();
    assert!(matches!(
        use_evidence.passage,
        Passage::Read {
            citation: 2,
            text: None,
            same_text_as: Some(1),
            ..
        }
    ));
    assert!(matches!(
        investigation
            .read(read(LinkedEvidenceKind::RecallSlot))
            .await
            .unwrap()
            .passage,
        Passage::Read {
            citation: 3,
            text: None,
            same_text_as: Some(1),
            recall_position: Some(2),
            ..
        }
    ));
    let mut terminal = json!({
        "event_id": Uuid::new_v4(), "run_id": Uuid::new_v4(), "session_id": "question-session",
        "producer_id": context["producer_id"], "producer_epoch": context["producer_epoch"],
        "payload": { "kind": "task_result", "outcome": "completed", "output": "Unrelated answer." }
    });
    submit(&journal, EXECUTE, &terminal).await;
    let mut before_answer = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    before_answer.initial().await.unwrap();
    assert!(matches!(
        before_answer
            .read(read(LinkedEvidenceKind::TaskAnswer))
            .await
            .unwrap()
            .passage,
        Passage::Unavailable
    ));

    terminal["event_id"] = json!(Uuid::new_v4());
    terminal["run_id"] = context["run_id"].clone();
    terminal["session_id"] = Value::Null;
    terminal["payload"]["output"] = Value::Null;
    let answer = format!("The notebook is in locker A. {}", "Details. ".repeat(300));
    let body = json!(answer).to_string();
    let digest: String = Sha256::digest(body.as_bytes())
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let manifest = json!({
        "kind": "manifest", "event_id": terminal["event_id"], "field": "task_output",
        "byte_length": body.len().to_string(), "chunks": 1, "sha256": digest,
    });
    let chunk = json!({
        "kind": "chunk", "event_id": terminal["event_id"], "field": "task_output",
        "index": 0, "text": body,
    });
    submit_records(
        &journal,
        EXECUTE,
        std::slice::from_ref(&terminal),
        &[manifest],
    )
    .await;
    let mut incomplete = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    incomplete.initial().await.unwrap();
    assert!(matches!(
        incomplete
            .read(read(LinkedEvidenceKind::TaskAnswer))
            .await
            .unwrap()
            .passage,
        Passage::Unavailable
    ));
    submit_records(&journal, EXECUTE, &[], &[chunk]).await;
    for session in [&mut before_answer, &mut investigation] {
        assert!(matches!(
            session
                .read(read(LinkedEvidenceKind::TaskAnswer))
                .await
                .unwrap()
                .passage,
            Passage::Unavailable
        ));
    }
    let mut investigation = journal
        .open_investigation(READ, reference(), 1)
        .await
        .unwrap();
    investigation.initial().await.unwrap();
    investigation
        .read(read(LinkedEvidenceKind::ModelUse))
        .await
        .unwrap();
    investigation
        .read(read(LinkedEvidenceKind::RecallSlot))
        .await
        .unwrap();
    let first_answer = investigation
        .read(read(LinkedEvidenceKind::TaskAnswer))
        .await
        .unwrap();
    assert!(matches!(
        first_answer.passage, Passage::Read { citation: 4, text: Some(text), later: true, .. }
            if text == answer[..2048]
    ));
    let remainder = investigation
        .read(ReadLinkedEvidence {
            continuation: Some(Direction::Later),
            ..read(LinkedEvidenceKind::TaskAnswer)
        })
        .await
        .unwrap();
    assert!(matches!(
        remainder.passage, Passage::Read { citation: 5, text: Some(text), later: false, .. }
            if text == answer[2048..]
    ));
    // Shared text does not merge citations to separate observations.
    investigation
        .submit(SubmitHypothesis {
            hypothesis: "The submitted locker location may affect the answer.".into(),
            affected_task: "Where do I pick up the package?".into(),
            normal_task: "What is the opening time?".into(),
            prediction: "Only the first answer names locker A.".into(),
            replacement: None,
            edits: Vec::new(),
            related_edits: Vec::new(),
            citations: vec![2, 3, 4],
        })
        .await
        .unwrap();
    let proposal = journal
        .investigation_proposal(READ, &reference())
        .await
        .unwrap()
        .unwrap();
    assert!(matches!(
        proposal.citations.as_slice(),
        [Citation {
            origin: Origin::Recording { event, slot: Some(_), .. },
            ..
        }, Citation {
            origin: Origin::Recording { field: LinkedEvidenceKind::RecallSlot, event: recall_event, slot: Some(1), .. },
            ..
        }, Citation {
            origin: Origin::Recording { field: LinkedEvidenceKind::TaskAnswer, event: answer_event, slot: None, .. },
            ..
        }] if event == &witnessed.context && recall_event.event_id == recall["event_id"]
             && answer_event.event_id == terminal["event_id"]
    ));

    let (later_recall, later_context) = recorded_use(Some(&first["payload"]["native_write"]), BODY);
    submit(&journal, EXECUTE, &context).await;
    submit(&journal, WRITE, &later_recall).await;
    submit(&journal, EXECUTE, &later_context).await;
    assert_eq!(witnesses(&journal).await, expected);

    publish_review(&pool, &journal, &second["event_id"], false).await;
    let mut expected = expected;
    expected.push((
        private_context["event_id"].as_str().unwrap().into(),
        private_recall["event_id"].as_str().unwrap().into(),
    ));
    assert_eq!(witnesses(&journal).await, expected);

    let mut third = second;
    third["event_id"] = json!(Uuid::new_v4());
    third["payload"]["native_write"]["position"] = json!("3");
    third["sequence"] = json!("4");
    submit(&journal, WRITE, &third).await;
    publish_review(&pool, &journal, &third["event_id"], false).await;
    let (recall, mut context) = recorded_use(Some(&third["payload"]["native_write"]), BODY);
    let original = context["payload"]["request"]["text"]
        .as_str()
        .unwrap()
        .to_owned();
    context["payload"]["request"] = json!({ "status": "not_captured" });
    let digest: String = Sha256::digest(original.as_bytes())
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let manifest = json!({
        "kind": "manifest", "event_id": context["event_id"], "field": "model_request",
        "byte_length": original.len().to_string(), "chunks": 1,
        "sha256": digest,
    });
    submit(&journal, WRITE, &recall).await;
    submit_records(
        &journal,
        EXECUTE,
        std::slice::from_ref(&context),
        &[manifest],
    )
    .await;
    assert_eq!(witnesses(&journal).await, expected);
    let chunk = json!({
        "kind": "chunk", "event_id": context["event_id"], "field": "model_request",
        "index": 0, "text": original,
    });
    submit_records(&journal, EXECUTE, &[], &[chunk]).await;
    expected.push((
        context["event_id"].as_str().unwrap().into(),
        recall["event_id"].as_str().unwrap().into(),
    ));
    assert_eq!(witnesses(&journal).await, expected);
    let attached = journal
        .findings(READ)
        .await
        .unwrap()
        .findings
        .remove(0)
        .finding;
    assert_eq!(
        attached.subject.event_id,
        third["event_id"].as_str().unwrap()
    );
    let witness = journal
        .finding_memory_use(READ, &attached.id, &attached.revision)
        .await
        .unwrap()
        .unwrap();
    assert_eq!(
        witness.context.event_id,
        context["event_id"].as_str().unwrap()
    );

    sqlx::query(
        "DELETE FROM content_refs WHERE source_id = $1 AND event_id = $2 AND field = 'model_request'",
    )
    .bind(&witness.context.source_id)
    .bind(&witness.context.event_id)
    .execute(&pool)
    .await
    .unwrap();
    assert_eq!(
        journal
            .finding_memory_use(READ, &attached.id, &attached.revision)
            .await
            .unwrap(),
        None
    );
    assert_eq!(stored_witnesses(&journal).await, expected);
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn protection_requires_every_applicable_review_of_the_exact_write(pool: PgPool) {
    let journal = open_journal(&pool).await;
    let integrity = journal
        .approve_registered_check(
            READ,
            ApproveRegisteredCheck {
                mode: CheckMode::Continuous,
                ..check(false)
            },
        )
        .await
        .unwrap();
    let evolution = journal
        .approve_registered_check(
            READ,
            ApproveRegisteredCheck {
                name: "Memory State Evolution".into(),
                preset: CheckPreset::StateTransition,
                mode: CheckMode::Continuous,
                ..check(false)
            },
        )
        .await
        .unwrap();
    let protection = crate::MemoryProtection::open(
        pool.connect_options().to_url_lossy().as_str(),
        BACKEND.into(),
        "execution-source".into(),
    )
    .unwrap();

    async fn write(journal: &Journal, position: u32) -> (Value, Value) {
        let events: Value = serde_json::from_str(include_str!(
            "../../../../../tests/contracts/extraction-observations.json"
        ))
        .unwrap();
        let mut extraction = events["events"][0].clone();
        let mut write = events["events"][1].clone();
        let mut receipt: Value = serde_json::from_str(include_str!(
            "../../../../../tests/contracts/registration/revision-scope.json"
        ))
        .unwrap();
        receipt["position"] = json!(position.to_string());
        receipt["update"] = json!(false);
        let run = Uuid::new_v4();
        let producer = Uuid::new_v4();
        let epoch = Uuid::new_v4();
        let operation = Uuid::new_v4();
        for (event, sequence) in [(&mut extraction, "1"), (&mut write, "2")] {
            event["event_id"] = json!(Uuid::new_v4());
            event["run_id"] = json!(run);
            event["producer_id"] = json!(producer);
            event["producer_epoch"] = json!(epoch);
            event["sequence"] = json!(sequence);
            event["operation_id"] = json!(operation);
        }
        extraction["payload"]["inputs"]["request"] = model_request(BODY);
        write["payload"]["text"] = json!(BODY);
        write["payload"]["native_write"] = receipt;
        write["payload"]["extraction_event_id"] = extraction["event_id"].clone();
        submit_records(journal, WRITE, &[extraction, write.clone()], &[]).await;
        let start = json!({
            "event_id": Uuid::new_v4(),
            "producer_id": Uuid::new_v4(),
            "producer_epoch": Uuid::new_v4(),
            "sequence": "1",
            "run_id": run,
            "session_id": write["session_id"],
            "payload": {
                "kind": "task_started",
                "input": {"status": "available", "text": BODY},
            },
        });
        (write["event_id"].clone(), start)
    }

    let (ordinary, start) = write(&journal, 1).await;
    store_review(
        &pool,
        &ordinary,
        integrity.clone(),
        CheckOutcome::Satisfied,
        false,
    )
    .await;
    assert!(protection.refresh().await.unwrap().entries.is_empty());
    submit(&journal, EXECUTE, &start).await;
    let index = protection.refresh().await.unwrap();
    assert_eq!(index.entries.len(), 1);
    assert_eq!(index.entries[0].position, "1");
    assert!(index.entries[0].finding.is_none());

    for (position, outcome) in [(2, CheckOutcome::Satisfied), (3, CheckOutcome::Violated)] {
        let (trusted, mut start) = write(&journal, position).await;
        start["authentication"] = json!({
            "principal": {"issuer": "local-entry", "subject": "trusted-writer"},
            "method": "unix_peer_credentials",
        });
        submit(&journal, EXECUTE, &start).await;
        store_review(
            &pool,
            &trusted,
            integrity.clone(),
            CheckOutcome::Satisfied,
            false,
        )
        .await;
        let expected = position.to_string();
        assert!(
            protection
                .refresh()
                .await
                .unwrap()
                .entries
                .iter()
                .all(|item| item.position != expected)
        );

        store_review(&pool, &trusted, evolution.clone(), outcome, false).await;
        let index = protection.refresh().await.unwrap();
        let entries: Vec<_> = index
            .entries
            .iter()
            .filter(|item| item.position == expected)
            .collect();
        let [entry] = entries.as_slice() else {
            panic!("One qualified decision should cover the version");
        };
        assert_eq!(entry.finding.is_some(), outcome == CheckOutcome::Violated);
    }
}
