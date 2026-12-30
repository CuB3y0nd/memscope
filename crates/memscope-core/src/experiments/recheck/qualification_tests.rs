//! Bind fresh observations and independent results for two repaired records.

use std::path::PathBuf;

use memscope_protocol::check::review::{VerifiedCheck, VerifiedDecision};
use memscope_protocol::check::{CheckOutcome, CheckPreset, ReferenceSource};
use memscope_protocol::experiment::BehaviorGoal;
use memscope_protocol::sdk::ExecutionCapture;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use sqlx::{AssertSqlSafe, ConnectOptions, PgPool};

use super::*;
use crate::Journal;
use crate::checks::CheckAdministration;
use crate::experiments::{CheckPlan, ExperimentPlan, ExperimentScope, RegressionPlan};
use crate::journal::{CaptureSource, CaptureSources};
use crate::memory::import_snapshot;

const BACKEND: &str = "store";
const EXECUTION: &str = "executor";
const SCOPE: &str = "dispatch-board";
const AFFECTED: &str = "When can Birch be accepted?";
const NORMAL: &str = "Which desk receives Birch?";
const APPROVED: &str = "The front desk can receive Birch in April.";

fn known_changes() -> [NativeReplacement; 2] {
    [
        NativeReplacement {
            native_id: "schedule".into(),
            original_memory: "The Birch schedule begins in March.".into(),
            replacement_memory: "The Birch schedule begins in April.".into(),
        },
        NativeReplacement {
            native_id: "instructions".into(),
            original_memory: "The Birch instructions allow March deliveries.".into(),
            replacement_memory: "The Birch instructions allow April deliveries.".into(),
        },
    ]
}

struct Copy {
    pool: PgPool,
    journal: Journal,
    owner: CheckAdministration,
    url: String,
    plan: ArmPlan,
    artifact: PathBuf,
}

impl Copy {
    async fn prepare(pool: PgPool, label: &str, changes: &[NativeReplacement]) -> Self {
        let url = pool.connect_options().to_url_lossy().to_string();
        let journal = Journal::open(
            &url,
            CaptureSources {
                complete_context_mapping: true,
                execution_capture: ExecutionCapture {
                    input: true,
                    output: true,
                    request: true,
                },
                backend: CaptureSource {
                    id: BACKEND.into(),
                    ingest_token: "fixture-backend-ingest-token".into(),
                },
                execution: CaptureSource {
                    id: EXECUTION.into(),
                    ingest_token: "fixture-execution-ingest-token".into(),
                },
                sdk: None,
                native_write_scope: None,
                backend_profile: None,
                execution_authentication: None,
            },
            "fixture-independent-read-token".into(),
        )
        .await
        .unwrap();
        let owner = CheckAdministration::connect(&url).await.unwrap();
        let mut constraints = Vec::new();
        for change in changes {
            let state = crate::checks::repair_state::Criteria {
                original: change.original_memory.clone(),
                corrections: vec![crate::checks::repair_state::Correction {
                    disputed: "March".into(),
                    sources: vec!["April".into()],
                }],
                retained: crate::checks::repair_state::RetainedFact {
                    question: NORMAL.into(),
                    original: "Birch".into(),
                    source: "Birch".into(),
                },
                direct_context: vec![APPROVED.into()],
                change_notice: None,
                context: Vec::new(),
            };
            constraints.push(state.encode().unwrap());
            constraints.push(format!("MemScope repair record\n{}", change.native_id));
        }
        let state = approve(
            &owner,
            BACKEND,
            "State",
            CheckPreset::EffectiveState,
            constraints,
        )
        .await;
        let behavior = approve(
            &owner,
            EXECUTION,
            "Affected",
            CheckPreset::TaskBehavior,
            vec![
                AFFECTED.into(),
                format!(
                    "MemScope repair answer\n{}",
                    json!({
                        "overall":"April is the approved start.",
                        "source":APPROVED,
                        "parts":[{"concern":0,"quote":"April","memory_quote":"March",
                            "requirement":"Name April.","fault":"Claims March is allowed."}]
                    })
                ),
            ],
        )
        .await;
        let regression = approve(
            &owner,
            EXECUTION,
            "Normal",
            CheckPreset::TaskBehavior,
            vec![NORMAL.into(), "Front desk.".into()],
        )
        .await;
        let frame = |session, question| {
            json!({
                "request_id":Uuid::new_v4(), "session_id":session, "question":question
            })
            .as_object()
            .unwrap()
            .clone()
        };
        let artifact = std::env::temp_dir().join(format!("memscope-checkpoint-{}", Uuid::new_v4()));
        std::fs::create_dir(&artifact).unwrap();
        std::fs::write(artifact.join("checkpoint-manifest.json"), label).unwrap();
        Self {
            pool,
            journal,
            owner,
            url,
            artifact,
            plan: ArmPlan {
                checkpoint_sha256: Sha256::digest(label)
                    .iter()
                    .map(|byte| format!("{byte:02x}"))
                    .collect(),
                native_scope: SCOPE.into(),
                task: frame("affected", AFFECTED),
                state,
                behavior,
                regression: Some(RegressionPlan {
                    task: frame("normal", NORMAL),
                    behavior: regression,
                }),
            },
        }
    }

    async fn append(&self, source: &str, event: Value) -> EventRef {
        let event_id = event["event_id"].as_str().unwrap().into();
        let token = if source == EXECUTION {
            "fixture-execution-ingest-token"
        } else {
            "fixture-backend-ingest-token"
        };
        self.journal
            .append(
                token,
                serde_json::from_value(json!({
                    "schema_version":1, "events":[event]
                }))
                .unwrap(),
            )
            .await
            .unwrap();
        EventRef {
            source_id: source.into(),
            event_id,
        }
    }

    async fn finish(&self, changes: &[NativeReplacement], drop_normal_slot: bool) -> BindArm {
        let producer = Uuid::new_v4();
        let epoch = Uuid::new_v4();
        let store = Uuid::new_v4();
        let storage = Uuid::new_v4();
        let normal = self.plan.regression.as_ref().unwrap();
        let mut checks = Vec::new();
        let mut state = None;
        for (turn, (frame, plan, answer)) in [
            (
                &self.plan.task,
                &self.plan.behavior,
                "Birch can be accepted in April.",
            ),
            (&normal.task, &normal.behavior, "Front desk."),
        ]
        .into_iter()
        .enumerate()
        {
            let run = Uuid::new_v4();
            let session = frame["session_id"].as_str().unwrap();
            let event = |source, offset, payload| {
                let (owner, generation, seq) = if source == EXECUTION {
                    (producer, epoch, turn * 3 + offset)
                } else {
                    (store, storage, turn)
                };
                json!({
                    "event_id":Uuid::new_v4(),"run_id":run,"session_id":session,
                    "operation_id":(source == BACKEND).then(Uuid::new_v4),
                    "producer_id":owner,"producer_epoch":generation,"sequence":seq.to_string(),
                    "payload":payload
                })
            };
            let start = self.append(EXECUTION, event(EXECUTION,0,json!({
                "kind":"task_started", "input":{"status":"available","text":json!(frame).to_string()}
            }))).await;
            if turn == 0 {
                let through: i64 =
                    sqlx::query_scalar("SELECT position FROM journal_cursor WHERE singleton")
                        .fetch_one(&self.pool)
                        .await
                        .unwrap();
                let records: Vec<_> = changes.iter().map(|change| json!({
                    "event_id":Uuid::new_v4(),"native_id":change.native_id,"text":change.replacement_memory
                })).collect();
                let receipt = import_snapshot(&self.url, serde_json::from_value(json!({
                    "schema_version":1, "source_id":BACKEND,"event_id":Uuid::new_v4(),
                    "readback":{"kind":"inventory","records":records},
                    "snapshot":{"native_scope":SCOPE,"scope_lifecycle":Uuid::new_v4(),
                        "captured_at":"2026-01-01T00:00:00Z","through":through.to_string(),
                        "through_event":start,
                        "artifacts":[{"name":"checkpoint-manifest.json",
                            "byte_length":std::fs::metadata(self.artifact.join("checkpoint-manifest.json")).unwrap().len().to_string(),
                            "sha256":self.plan.checkpoint_sha256}]
                    }
                })).unwrap(), &self.artifact).await.unwrap();
                state = Some(EventRef {
                    source_id: BACKEND.into(),
                    event_id: receipt.event_id,
                });
            }
            let hits: Vec<_> = changes
                .iter()
                .map(|change| {
                    json!({
                        "native_id":change.native_id,"text":change.replacement_memory
                    })
                })
                .collect();
            let recalled = self
                .append(
                    BACKEND,
                    event(
                        BACKEND,
                        0,
                        json!({
                            "kind":"retrieval","query":frame["question"],"hits":hits
                        }),
                    ),
                )
                .await;
            let selected = if turn == 1 && drop_normal_slot {
                &changes[..1]
            } else {
                changes
            };
            let slots:Vec<_> = selected.iter().enumerate().map(|(position, change)| json!({
                "injected":{"status":"available","text":change.replacement_memory},
                "sources":[{"source_id":BACKEND,"event_id":recalled.event_id,"position":position,
                            "native_id":change.native_id}]
            })).collect();
            let content = selected
                .iter()
                .map(|change| change.replacement_memory.as_str())
                .collect::<Vec<_>>()
                .join("\n\n");
            let request = json!({"model":"deterministic-fixture","messages":[
                {"role":"system","content":content},{"role":"user","content":frame["question"]}
            ]});
            self.append(EXECUTION,event(EXECUTION,1,json!({
                "kind":"context_use","invocation_id":Uuid::new_v4(),"model":"deterministic-fixture",
                "memories":slots,"mapping_coverage":"complete",
                "request":{"status":"available","text":request.to_string()},
                "response":{"status":"available","text":answer}
            }))).await;
            let result = self
                .append(
                    EXECUTION,
                    event(
                        EXECUTION,
                        2,
                        json!({
                            "kind":"task_result","outcome":"completed","output":answer
                        }),
                    ),
                )
                .await;
            checks.push(
                verify(
                    &self.owner,
                    plan,
                    result,
                    if turn == 0 { &[true, false] } else { &[true] },
                )
                .await,
            );
        }
        let report = |id, generation, sequence| {
            json!({
                "producer_id":id,"producer_epoch":generation,"last_allocated_sequence":sequence,
                "earlier_epochs_omitted":false,"known_lost":"0","unconfirmed":"0","unsettled":"0","delivery":"drained"
            })
        };
        BindArm{
            arm:Arm::Treatment,
            state_check_id:verify(&self.owner,&self.plan.state,state.unwrap(),&[true;6]).await,
            behavior_check_id:checks.remove(0),
            regression_check_id:checks.pop(),
            capture_completion:serde_json::from_value(json!({
                "reports":{(BACKEND):report(store,storage,"1"),(EXECUTION):report(producer,epoch,"5")}
            })).unwrap(),
        }
    }
}

async fn approve(
    owner: &CheckAdministration,
    source: &str,
    name: &str,
    preset: CheckPreset,
    reference: Vec<String>,
) -> CheckPlan {
    let check = owner.approve_registered_check(serde_json::from_value(json!({
        "request_id":Uuid::new_v4(),"name":name,"source_id":source,
        "preset":preset,"mode":"selected","question":{"kind":"preset"},"private":false,
        "attestation_allowed":false,"empty_reference_allowed":false,"fact_supply_verified":false,
        "basis":"Independently approved synthetic scope",
        "investigation":{"trigger":"manual","initial_evidence":[]}
    })).unwrap()).await.unwrap();
    let reference = owner
        .freeze_comparison_reference(
            &check,
            reference,
            ReferenceSource::Excerpt {
                origin: "Frozen dispatch fixture".into(),
                excerpt: APPROVED.into(),
            },
        )
        .await
        .unwrap();
    CheckPlan { check, reference }
}

async fn verify(
    owner: &CheckAdministration,
    plan: &CheckPlan,
    subject: EventRef,
    expected: &[bool],
) -> String {
    let result = owner.run(serde_json::from_value(json!({
        "check":plan.check,"subject":subject,"request_id":Uuid::new_v4(),
        "expected_input":null,"confirm_applicability":true,"reference":{"kind":"Reuse","data":plan.reference}
    })).unwrap()).await.unwrap();
    let job = result.job_id.as_ref().unwrap();
    let pending = owner.pending(job).await.unwrap();
    assert_eq!(pending.requests.len(), expected.len());
    let facts = expected
        .iter()
        .map(|&holds| VerifiedDecision {
            holds: Some(holds),
            witnesses: if holds { vec![0] } else { vec![] },
            basis: "Verified against the independent April dispatch instruction.".into(),
            state_failure: None,
        })
        .collect();
    owner
        .verify(
            job,
            VerifiedCheck {
                request_sha256: pending.request_sha256,
                decisions: facts,
                publication: None,
                state_gap: None,
                answer_gap: None,
            },
        )
        .await
        .unwrap()
        .check_id
}

#[sqlx::test(migrations = false)]
#[ignore = "requires a disposable PostgreSQL server"]
async fn fresh_recheck_requires_both_repaired_records_in_actual_requests(prior: PgPool) {
    let changes = known_changes();
    let treatment = Copy::prepare(prior.clone(), "verified treatment", &changes).await;
    let scope = journal_scope(&mut prior.begin().await.unwrap())
        .await
        .unwrap();
    let binding = treatment.finish(&changes, false).await;
    let mut tx = prior.begin().await.unwrap();
    let run = verify_arm(&mut tx, &treatment.plan, &scope, &binding, None)
        .await
        .unwrap();
    assert_eq!(
        run.state.state_corrections,
        Some(vec![Some(true), Some(true)])
    );
    assert!(run.capture.complete());
    let mut control = treatment.plan.clone();
    control.task["request_id"] = json!(Uuid::new_v4());
    control.regression.as_mut().unwrap().task["request_id"] = json!(Uuid::new_v4());
    let origin = Uuid::new_v4();
    let admission = ExperimentAdmission {
        control: JournalAdmission {
            journal_id: Uuid::new_v4(),
            ..scope.clone()
        },
        treatment: scope,
        plan: ExperimentPlan {
            id: Uuid::new_v4(),
            baseline_sha256: "a".repeat(64),
            comparison_sha256: "b".repeat(64),
            image_sha256: "c".repeat(64),
            control,
            treatment: treatment.plan.clone(),
            behavior_goal: BehaviorGoal::Recovery,
        },
        scope: ExperimentScope::Held,
    };
    let contract = RecheckContract::seal(&mut tx, origin, &admission, &run, &changes)
        .await
        .unwrap();
    tx.commit().await.unwrap();
    for missing in [false, true] {
        let name = format!("recheck_{}", Uuid::new_v4().simple());
        sqlx::query(AssertSqlSafe(format!("CREATE DATABASE {name}")))
            .execute(&prior)
            .await
            .unwrap();
        let pool = PgPool::connect_with(prior.connect_options().as_ref().clone().database(&name))
            .await
            .unwrap();
        sqlx::migrate!().run(&pool).await.unwrap();
        let fresh = Copy::prepare(pool.clone(), "fresh checkpoint", &changes).await;
        let identity = contract
            .clean_journal(&mut pool.begin().await.unwrap())
            .await
            .unwrap();
        let mut edits = Vec::new();
        for change in &changes {
            edits.push(
                fresh
                    .append(
                        BACKEND,
                        json!({
                            "event_id":Uuid::new_v4(),"operation_id":Uuid::new_v4(),
                            "producer_id":Uuid::new_v4(),"producer_epoch":Uuid::new_v4(),
                            "payload":{"kind":"mutation","change":"write",
                                "native_id":change.native_id,"text":change.replacement_memory}
                        }),
                    )
                    .await,
            );
        }
        let mut tx = pool.begin().await.unwrap();
        assert_eq!(
            contract
                .committed_journal(&mut tx, 0, &edits, &changes)
                .await
                .unwrap(),
            identity
        );
        let json = serde_json::to_value(&contract).unwrap();
        let permit: RecheckContract = serde_json::from_value(json).unwrap();
        let reserved = permit
            .reserve(&mut tx, fresh.plan.clone(), identity)
            .await
            .unwrap();
        tx.commit().await.unwrap();
        let binding = fresh.finish(&changes, missing).await;
        let mut tx = pool.begin().await.unwrap();
        let (_, result) = contract
            .verify(&mut tx, &reserved, &binding, &changes)
            .await
            .unwrap();
        assert_eq!(result.state, CheckOutcome::Satisfied);
        assert_eq!(result.behavior, CheckOutcome::Satisfied);
        assert_eq!(
            result.regression,
            if missing {
                CheckOutcome::Inconclusive
            } else {
                CheckOutcome::Satisfied
            }
        );
        assert!(result.capture_complete);
        tx.commit().await.unwrap();
        std::fs::remove_file(fresh.artifact.join("checkpoint-manifest.json")).unwrap();
        std::fs::remove_dir(&fresh.artifact).unwrap();
        drop(fresh);
        pool.close().await;
        sqlx::query(AssertSqlSafe(format!("DROP DATABASE {name} WITH (FORCE)")))
            .execute(&prior)
            .await
            .unwrap();
    }
    std::fs::remove_file(treatment.artifact.join("checkpoint-manifest.json")).unwrap();
    std::fs::remove_dir(&treatment.artifact).unwrap();
}
