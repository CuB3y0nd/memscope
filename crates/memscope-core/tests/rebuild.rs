//! Verify that an isolated Journal can reconstruct its derived historical evidence.

use memscope_core::{CaptureSource, CaptureSources, Error, Journal};
use memscope_protocol::EventBatch;
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};

const INGEST: &str = "rebuild-test-ingest-credential";
const EXECUTION_TOKEN: &str = "rebuild-test-execution-credential";
const READ: &str = "rebuild-test-read-credential";
const SOURCE: &str = "contract-source";
const EXECUTION_SOURCE: &str = "execution-source";
const EARLIER_CAPTURE: &str = "453602f7-1d69-4ac9-9c7e-6e92fe80750e";
const RECALL: &str = "22af89b0-e40f-4f74-87e6-4799367482b7";
const ORIGINAL_RUN: &str = "c67d442b-ad05-4495-95a5-05f1cc08b83a";
const LATER_CAPTURE: &str = "00000000-0000-4000-8000-000000000001";
const SAME_TEXT: &str = "00000000-0000-4000-8000-000000000002";

fn fixture_id(number: u8) -> String {
    format!("00000000-0000-4000-8000-{number:012x}")
}

fn sources(backend: &str, execution: &str) -> CaptureSources {
    CaptureSources {
        native_write_scope: None,
        execution_authentication: None,
        backend_profile: None,
        backend: CaptureSource {
            id: backend.into(),
            ingest_token: INGEST.into(),
        },
        execution: CaptureSource {
            id: execution.into(),
            ingest_token: EXECUTION_TOKEN.into(),
        },
    }
}

async fn append(journal: &Journal, token: &str, events: Vec<Value>) -> Value {
    let batch: EventBatch = serde_json::from_value(json!({
        "schema_version": 1,
        "events": events,
    }))
    .expect("valid observation fixture");
    serde_json::to_value(journal.append(token, batch).await.expect("record evidence"))
        .expect("serializable receipts")
}

async fn record_history(journal: &Journal) {
    let observations: Value =
        serde_json::from_str(include_str!("../../../tests/contracts/observations.json"))
            .expect("valid observation fixture");
    let run: Value = serde_json::from_str(include_str!(
        "../../../tests/contracts/run-observations.json"
    ))
    .expect("valid run fixture");

    let write = observations["events"][0].clone();
    let mut recall = observations["events"][1].clone();
    let repeated_hit = recall["payload"]["hits"][0].clone();
    recall["payload"]["hits"]
        .as_array_mut()
        .expect("recall hits")
        .push(repeated_hit);
    let context = run["events"][0].clone();

    append(journal, EXECUTION_TOKEN, vec![context.clone()]).await;
    let receipt = append(journal, INGEST, vec![recall.clone()]).await;
    assert_eq!(append(journal, INGEST, vec![recall.clone()]).await, receipt);
    append(journal, INGEST, vec![write.clone()]).await;
    append(journal, EXECUTION_TOKEN, vec![run["events"][1].clone()]).await;

    let mut later = write.clone();
    later["event_id"] = json!(LATER_CAPTURE);
    later["payload"]["text"] = json!("The deployment uses the east region.");
    let deletion = json!({
        "event_id": fixture_id(16),
        "session_id": write["session_id"],
        "payload": {
            "kind": "mutation",
            "change": "delete",
            "native_id": write["payload"]["native_id"],
        }
    });
    let mut same_text = write;
    same_text["event_id"] = json!(SAME_TEXT);
    append(
        journal,
        INGEST,
        vec![
            later,
            deletion,
            same_text,
            observations["events"][2].clone(),
        ],
    )
    .await;

    let mut second_use = context.clone();
    second_use["event_id"] = json!(fixture_id(3));
    second_use["payload"]["run_id"] = json!(fixture_id(4));
    second_use["payload"]["retrieval"]["event_id"] = json!(fixture_id(11));
    let mut second_recall = recall.clone();
    second_recall["event_id"] = json!(fixture_id(11));
    second_recall["payload"]["run_id"] = json!(fixture_id(4));
    let mut wrong_session = context.clone();
    wrong_session["event_id"] = json!(fixture_id(5));
    wrong_session["session_id"] = json!("another-session");
    wrong_session["payload"]["run_id"] = json!(fixture_id(6));
    wrong_session["payload"]["retrieval"]["event_id"] = json!(fixture_id(12));
    let mut mismatched_recall = recall.clone();
    mismatched_recall["event_id"] = json!(fixture_id(12));
    mismatched_recall["payload"]["run_id"] = json!(fixture_id(6));
    let mut pending = context;
    pending["event_id"] = json!(fixture_id(7));
    pending["payload"]["run_id"] = json!(fixture_id(8));
    pending["payload"]["retrieval"]["event_id"] = json!(fixture_id(9));
    recall["event_id"] = json!(fixture_id(9));
    recall["payload"]["run_id"] = json!(fixture_id(8));
    recall["payload"]["hits"][0]["mutation_event_id"] = json!(fixture_id(10));
    append(
        journal,
        INGEST,
        vec![second_recall, mismatched_recall, recall],
    )
    .await;
    append(
        journal,
        EXECUTION_TOKEN,
        vec![second_use, wrong_session, pending],
    )
    .await;
}

async fn captured_version_id(journal: &Journal, event_id: &str) -> String {
    journal
        .events(READ, Some((SOURCE, event_id)), false)
        .await
        .expect("read capture event")
        .into_iter()
        .next()
        .and_then(|event| event.observed_version_id)
        .expect("the Journal resolved the capture's version")
}

async fn history(journal: &Journal, basic_id: &str) -> Value {
    let versions = journal.versions(READ).await.expect("read versions");
    let events = journal
        .events(READ, None, true)
        .await
        .expect("read Timeline");
    let first_events = journal
        .event_page(READ, true, Some(3), None)
        .await
        .expect("first Timeline page");
    let older_events = journal
        .event_page(READ, true, None, first_events.next_cursor.as_deref())
        .await
        .expect("older Timeline page");
    assert_eq!(first_events.through, older_events.through);
    let earlier = journal
        .version(READ, basic_id)
        .await
        .expect("read earlier version");
    let recall = journal
        .events(READ, Some((SOURCE, RECALL)), false)
        .await
        .expect("read original recall");
    let original = journal
        .run(READ, EXECUTION_SOURCE, ORIGINAL_RUN)
        .await
        .expect("read original run");
    let rejected = journal
        .run(READ, EXECUTION_SOURCE, &fixture_id(6))
        .await
        .expect("read unverified run");
    let pending = journal
        .run(READ, EXECUTION_SOURCE, &fixture_id(8))
        .await
        .expect("read pending version");
    let uses = journal
        .memory_uses(READ, basic_id)
        .await
        .expect("read earlier version uses");
    let observed_head = journal
        .observed_head(READ, basic_id)
        .await
        .expect("read current-state evidence");
    let first = journal
        .memory_use_page(READ, basic_id, Some(1), None)
        .await
        .expect("first use page");
    let next = journal
        .memory_use_page(
            READ,
            basic_id,
            None,
            Some(first.next_cursor.as_deref().expect("another use")),
        )
        .await
        .expect("second use page");
    assert_eq!(first.through, next.through);
    assert!(next.next_cursor.is_none());
    let history_first = journal
        .memory_history_page(READ, basic_id, Some(1), None)
        .await
        .expect("first observed-history page");
    let history_next = journal
        .memory_history_page(READ, basic_id, None, history_first.next_cursor.as_deref())
        .await
        .expect("second observed-history page");
    assert_eq!(history_first.through, history_next.through);
    assert!(history_next.next_cursor.is_some());
    json!({
        "versions": versions, "events": events, "earlier": earlier, "recall": recall,
        "original": original, "rejected": rejected, "pending": pending, "uses": uses,
        "use_pages": [first.uses, next.uses], "through": first.through,
        "timeline_pages": [first_events.events, older_events.events],
        "history_pages": [history_first.versions, history_next.versions],
        "history_through": history_first.through,
        "observed_head": observed_head,
    })
}

async fn retained_evidence(pool: &PgPool) -> Value {
    sqlx::query_scalar(
        "SELECT jsonb_build_object(
            'watermark', (SELECT position::text FROM journal_cursor),
            'events', (SELECT jsonb_agg(to_jsonb(event) ORDER BY position) FROM journal_events event)
         )",
    )
    .fetch_one(pool)
    .await
    .expect("read retained evidence")
}

async fn discard_projection(pool: &PgPool) {
    sqlx::raw_sql(
        "TRUNCATE memory_versions;
         DROP VIEW verified_context_recalls;
         DROP INDEX journal_recalled_versions, journal_context_retrieval;",
    )
    .execute(pool)
    .await
    .expect("discard derived state from the isolated database");
}

async fn rebuild_projection(pool: &PgPool) {
    let mut transaction = pool.begin().await.expect("begin offline rebuild");
    sqlx::raw_sql(include_str!(
        "../../../tests/integration/journal/rebuild/projection.sql"
    ))
    .execute(&mut *transaction)
    .await
    .expect("replay retained mutation observations");
    sqlx::raw_sql(include_str!("../migrations/0002_recall_provenance.sql"))
        .execute(&mut *transaction)
        .await
        .expect("recreate relationship view and indexes");
    transaction.commit().await.expect("finish offline rebuild");
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn reconstructs_historical_versions_and_verified_uses(pool: PgPool) {
    let url = pool.connect_options().to_url_lossy();
    let journal = Journal::open(url.as_str(), sources(SOURCE, EXECUTION_SOURCE), READ.into())
        .await
        .expect("migrate");
    discard_projection(&pool).await;
    rebuild_projection(&pool).await;
    assert!(
        journal
            .versions(READ)
            .await
            .expect("read empty version index")
            .is_empty()
    );
    assert_eq!(
        journal
            .event_page(READ, true, None, None)
            .await
            .expect("read empty Timeline")
            .through,
        "0"
    );

    record_history(&journal).await;

    let earlier = captured_version_id(&journal, EARLIER_CAPTURE).await;
    assert_ne!(earlier, EARLIER_CAPTURE);
    assert!(matches!(
        journal.version(READ, EARLIER_CAPTURE).await,
        Err(Error::NotFound)
    ));
    let later = captured_version_id(&journal, LATER_CAPTURE).await;
    let same_text = captured_version_id(&journal, SAME_TEXT).await;
    assert_ne!(same_text, earlier);

    let expected = history(&journal, &earlier).await;
    assert_eq!(expected["versions"].as_array().expect("versions").len(), 3);
    assert_eq!(expected["earlier"]["version_id"], earlier);
    assert_eq!(expected["earlier"]["captured_by"], EARLIER_CAPTURE);
    assert_eq!(
        expected["observed_head"],
        json!({
            "status": "unknown",
            "reason": "unordered_writes",
            "deletion": {"source_id": SOURCE, "event_id": fixture_id(16)}
        })
    );
    assert_eq!(
        expected["earlier"]["text"],
        "The deployment uses the west region."
    );
    assert_eq!(
        expected["recall"][0]["recall_versions"],
        json!([earlier, null, earlier])
    );
    assert_eq!(
        expected["original"]["context"]["retrieval"]["version_id"],
        earlier
    );
    assert_eq!(expected["original"]["result"]["output"]["region"], "west");
    assert_eq!(expected["uses"][0]["run_id"], fixture_id(4));
    assert_eq!(expected["uses"][1]["run_id"], ORIGINAL_RUN);
    assert_eq!(expected["uses"].as_array().expect("uses").len(), 2);
    assert_eq!(expected["rejected"]["context"]["retrieval"], Value::Null);
    assert_eq!(
        expected["pending"]["context"]["retrieval"]["event_id"],
        fixture_id(9)
    );
    assert_eq!(
        expected["pending"]["context"]["retrieval"]["version_id"],
        Value::Null
    );

    let raw = retained_evidence(&pool).await;
    for _ in 0..2 {
        discard_projection(&pool).await;
        assert!(matches!(
            journal.version(READ, &earlier).await,
            Err(Error::NotFound)
        ));
        assert!(matches!(
            journal.run(READ, EXECUTION_SOURCE, ORIGINAL_RUN).await,
            Err(Error::Storage(_))
        ));
        assert_eq!(retained_evidence(&pool).await, raw);

        rebuild_projection(&pool).await;
        assert_eq!(retained_evidence(&pool).await, raw);
        assert_eq!(history(&journal, &earlier).await, expected);
        for version in [&later, &same_text] {
            assert!(
                journal
                    .memory_uses(READ, version)
                    .await
                    .expect("unused version")
                    .is_empty()
            );
        }
        assert!(matches!(
            journal.memory_uses(INGEST, &earlier).await,
            Err(Error::Unauthorized)
        ));
        assert!(matches!(
            journal.run(READ, "unknown-source", ORIGINAL_RUN).await,
            Err(Error::NotFound)
        ));
    }

    let page = journal
        .memory_use_page(READ, &earlier, Some(1), None)
        .await
        .expect("continue a valid use list");
    let history_page = journal
        .memory_history_page(READ, &earlier, Some(1), None)
        .await
        .expect("continue a valid history list");
    assert!(matches!(
        Journal::open(
            url.as_str(),
            sources(SOURCE, "another-execution"),
            READ.into()
        )
        .await,
        Err(Error::SourceMismatch)
    ));
    let reopened = Journal::open(url.as_str(), sources(SOURCE, EXECUTION_SOURCE), READ.into())
        .await
        .expect("recover the registered source");
    assert!(matches!(
        reopened
            .memory_use_page(READ, &earlier, None, page.next_cursor.as_deref())
            .await,
        Err(Error::InvalidCursor)
    ));
    assert!(matches!(
        reopened
            .memory_history_page(READ, &earlier, None, history_page.next_cursor.as_deref())
            .await,
        Err(Error::InvalidCursor)
    ));
    assert_eq!(history(&reopened, &earlier).await, expected);
}
