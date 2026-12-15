//! Verify that an isolated Journal can reconstruct its derived historical evidence.

use memscope_core::{CaptureSource, CaptureSources, Error, Journal};
use memscope_protocol::CaptureCoverageQuery;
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
        sdk: None,
        execution_capture: memscope_protocol::ExecutionCapture {
            input: true,
            output: true,
            request: true,
        },
        native_write_scope: None,
        execution_authentication: None,
        complete_context_mapping: false,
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
    let written = append(journal, INGEST, vec![write.clone()]).await;
    assert_eq!(append(journal, INGEST, vec![write.clone()]).await, written);
    append(journal, EXECUTION_TOKEN, vec![run["events"][1].clone()]).await;

    let mut later = write.clone();
    later["event_id"] = json!(LATER_CAPTURE);
    later["payload"]["text"] = json!("The deployment uses the east region.");
    let deletion = json!({
        "event_id": fixture_id(16),
        "operation_id": fixture_id(116),
        "session_id": write["session_id"],
        "producer_id": write["producer_id"],
        "producer_epoch": write["producer_epoch"],
        "payload": {
            "kind": "mutation",
            "change": "delete",
            "native_id": write["payload"]["native_id"],
        }
    });
    let mut same_text = write;
    same_text["event_id"] = json!(SAME_TEXT);
    let gap_batch = serde_json::from_value(json!({
        "schema_version": 1,
        "events": [later, deletion, same_text],
        "gaps": [{
            "gap_id": fixture_id(21),
            "producer_id": observations["events"][0]["producer_id"],
            "producer_epoch": observations["events"][0]["producer_epoch"],
            "first_sequence": "10",
            "last_sequence": "11",
            "reason": "capture_failed"
        }]
    }))
    .expect("valid gap fixture");
    assert_eq!(
        journal
            .append(INGEST, gap_batch)
            .await
            .expect("record a gap")
            .len(),
        3
    );

    let mut second_use = context.clone();
    second_use["event_id"] = json!(fixture_id(3));
    second_use["run_id"] = json!(fixture_id(4));
    second_use["payload"]["invocation_id"] = json!(fixture_id(18));
    second_use["payload"]["memories"][0]["sources"][0]["event_id"] = json!(fixture_id(11));
    let mut second_recall = recall.clone();
    second_recall["event_id"] = json!(fixture_id(11));
    second_recall["run_id"] = json!(fixture_id(4));
    let mut wrong_session = context.clone();
    wrong_session["event_id"] = json!(fixture_id(5));
    wrong_session["session_id"] = json!("another-session");
    wrong_session["run_id"] = json!(fixture_id(6));
    wrong_session["payload"]["invocation_id"] = json!(fixture_id(19));
    wrong_session["payload"]["memories"][0]["sources"][0]["event_id"] = json!(fixture_id(12));
    let mut mismatched_recall = recall.clone();
    mismatched_recall["event_id"] = json!(fixture_id(12));
    mismatched_recall["run_id"] = json!(fixture_id(17));
    let mut pending = context;
    pending["event_id"] = json!(fixture_id(7));
    pending["run_id"] = json!(fixture_id(8));
    pending["payload"]["invocation_id"] = json!(fixture_id(20));
    pending["payload"]["memories"][0]["sources"][0]["event_id"] = json!(fixture_id(9));
    recall["event_id"] = json!(fixture_id(9));
    recall["run_id"] = json!(fixture_id(8));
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
        .event(READ, SOURCE, event_id)
        .await
        .expect("read capture event")
        .observed_version_id
        .expect("the Journal resolved the capture's version")
}

async fn history(journal: &Journal, version_id: &str) -> Value {
    let events = journal
        .event_page(READ, true, Some(100), None)
        .await
        .expect("read retained activity");
    assert!(
        events.next_cursor.is_none(),
        "rebuild fixture must fit one page"
    );
    let events = events.events;
    let mut versions = Vec::new();
    for id in events
        .iter()
        .filter_map(|event| event.observed_version_id.as_deref())
    {
        versions.push(
            journal
                .version(READ, id)
                .await
                .expect("read retained version"),
        );
    }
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
        .version(READ, version_id)
        .await
        .expect("read earlier version");
    let recall = journal
        .event(READ, SOURCE, RECALL)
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
        .memory_use_page(READ, version_id, Some(100), None)
        .await
        .expect("read earlier version uses")
        .uses;
    let observed_head = journal
        .observed_head(READ, version_id)
        .await
        .expect("read current-state evidence");
    let first = journal
        .memory_use_page(READ, version_id, Some(1), None)
        .await
        .expect("first use page");
    let next = journal
        .memory_use_page(
            READ,
            version_id,
            None,
            Some(first.next_cursor.as_deref().expect("another use")),
        )
        .await
        .expect("second use page");
    assert_eq!(first.through, next.through);
    assert!(next.next_cursor.is_none());
    let coverage = journal
        .capture_coverage(READ, SOURCE, CaptureCoverageQuery::default())
        .await
        .expect("read source coverage");
    assert_eq!(coverage.gaps.len(), 1);
    json!({
        "coverage": coverage,
        "versions": versions, "events": events, "earlier": earlier, "recall": recall,
        "original": original, "rejected": rejected, "pending": pending, "uses": uses,
        "use_pages": [first.uses, next.uses], "through": first.through,
        "timeline_pages": [first_events.events, older_events.events],
        "observed_head": observed_head,
    })
}

async fn retained_evidence(pool: &PgPool) -> Value {
    sqlx::query_scalar(
        "SELECT jsonb_build_object(
            'watermark', (SELECT position::text FROM journal_cursor),
            'events', (SELECT jsonb_agg(to_jsonb(event) ORDER BY position) FROM journal_events event),
            'gaps', (SELECT jsonb_agg(to_jsonb(gap) ORDER BY position) FROM journal_capture_gaps gap)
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
         DROP INDEX journal_recalled_versions;",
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
    assert_eq!(
        journal
            .event_page(READ, true, None, None)
            .await
            .expect("read empty Timeline")
            .through,
        "0"
    );

    record_history(&journal).await;
    let owned: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM journal_events e
         JOIN content_refs r USING (source_id, event_id)
         JOIN content_objects o USING (content_id)
         WHERE e.observed_version_id IS NOT NULL AND r.field = 'memory_body'
           AND o.verified AND e.observation #> '{payload,text}' IS NULL",
    )
    .fetch_one(&pool)
    .await
    .expect("inspect memory ownership");
    assert_eq!(owned, 3, "each memory body belongs to its capture once");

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
        expected["recall"]["recall_versions"],
        json!([earlier, null, earlier])
    );
    assert_eq!(
        expected["original"]["contexts"][0]["memories"][0]["sources"][0]["version_id"],
        earlier
    );
    assert_eq!(expected["original"]["result"]["output"]["region"], "west");
    assert_eq!(expected["uses"][0]["run_id"], fixture_id(4));
    assert_eq!(expected["uses"][1]["run_id"], ORIGINAL_RUN);
    assert_eq!(expected["uses"].as_array().expect("uses").len(), 2);
    assert_eq!(
        expected["rejected"]["contexts"][0]["memories"][0]["sources"][0],
        Value::Null
    );
    assert_eq!(
        expected["pending"]["contexts"][0]["memories"][0]["sources"][0]["event_id"],
        fixture_id(9)
    );
    assert_eq!(
        expected["pending"]["contexts"][0]["memories"][0]["sources"][0]["version_id"],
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
                    .memory_use_page(READ, version, None, None)
                    .await
                    .expect("unused version")
                    .uses
                    .is_empty()
            );
        }
        assert!(matches!(
            journal.memory_use_page(INGEST, &earlier, None, None).await,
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
    assert_eq!(history(&reopened, &earlier).await, expected);

    // Simulate removing one authorized body offline. Neither rebuilding the
    // projection nor retrying the capture may restore the removed content.
    sqlx::query(
        "WITH removed AS (
             DELETE FROM content_refs WHERE source_id = $1 AND event_id = $2
               AND field = 'memory_body' RETURNING content_id
         ) DELETE FROM content_objects USING removed
           WHERE content_objects.content_id = removed.content_id",
    )
    .bind(SOURCE)
    .bind(EARLIER_CAPTURE)
    .execute(&pool)
    .await
    .expect("remove one captured body");
    discard_projection(&pool).await;
    rebuild_projection(&pool).await;
    let mut retry: EventBatch =
        serde_json::from_str(include_str!("../../../tests/contracts/observations.json"))
            .expect("original write");
    retry
        .events
        .retain(|event| event.event_id == EARLIER_CAPTURE);
    assert_eq!(retry.events.len(), 1);
    assert!(matches!(
        reopened.append(INGEST, retry).await,
        Err(Error::Conflict)
    ));
    let version = reopened
        .version(READ, &earlier)
        .await
        .expect("retained identity");
    assert!(version.text.is_none());
    let detail = reopened
        .event(READ, SOURCE, EARLIER_CAPTURE)
        .await
        .expect("event");
    assert_eq!(
        detail.observed_version_id.as_deref(),
        Some(earlier.as_str())
    );
    let after = history(&reopened, &earlier).await;
    assert_eq!(after["uses"], expected["uses"]);
    assert_eq!(after["recall"], expected["recall"]);
    assert_eq!(after["earlier"]["text"], Value::Null);
    assert_eq!(after["versions"].as_array().unwrap().len(), 3);
    assert!(reopened.version(READ, &same_text).await.is_ok());

    // A late claim about the same version cannot borrow an earlier slot's proof.
    let fixture: Value =
        serde_json::from_str(include_str!("../../../tests/contracts/observations.json")).unwrap();
    let mut late = fixture["events"][1].clone();
    late["event_id"] = json!(fixture_id(90));
    late["operation_id"] = json!(fixture_id(91));
    append(&reopened, INGEST, vec![late]).await;
    let recorded = reopened.event(READ, SOURCE, &fixture_id(90)).await.unwrap();
    assert!(recorded.recall_versions.iter().all(Option::is_none));
}
