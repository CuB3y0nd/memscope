//! Verify that an isolated Journal can reconstruct its derived historical evidence.

use memscope_core::{Error, Journal};
use memscope_protocol::EventBatch;
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};

const INGEST: &str = "rebuild-test-ingest-credential";
const READ: &str = "rebuild-test-read-credential";
const SOURCE: &str = "support-demo";
const BASIC: &str = "453602f7-1d69-4ac9-9c7e-6e92fe80750e";
const RECALL: &str = "22af89b0-e40f-4f74-87e6-4799367482b7";
const ORIGINAL_RUN: &str = "c67d442b-ad05-4495-95a5-05f1cc08b83a";
const PRO: &str = "00000000-0000-4000-8000-000000000001";
const SAME_TEXT: &str = "00000000-0000-4000-8000-000000000002";

fn fixture_id(number: u8) -> String {
    format!("00000000-0000-4000-8000-{number:012x}")
}

async fn append(journal: &Journal, version: u8, events: Vec<Value>) -> Value {
    let batch: EventBatch = serde_json::from_value(json!({
        "schema_version": version,
        "events": events,
    }))
    .expect("valid observation fixture");
    serde_json::to_value(
        journal
            .append(INGEST, batch)
            .await
            .expect("record evidence"),
    )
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

    append(journal, 2, vec![context.clone()]).await;
    let receipt = append(journal, 1, vec![recall.clone()]).await;
    assert_eq!(append(journal, 1, vec![recall.clone()]).await, receipt);
    append(journal, 1, vec![write.clone()]).await;
    append(journal, 2, vec![run["events"][1].clone()]).await;

    let mut pro = write.clone();
    pro["event_id"] = json!(PRO);
    pro["payload"]["text"] = json!("Cedar account Maple uses the Pro plan.");
    let mut same_text = write;
    same_text["event_id"] = json!(SAME_TEXT);
    append(
        journal,
        1,
        vec![pro, same_text, observations["events"][2].clone()],
    )
    .await;

    let mut second_use = context.clone();
    second_use["event_id"] = json!(fixture_id(3));
    second_use["payload"]["run_id"] = json!(fixture_id(4));
    let mut wrong_session = context.clone();
    wrong_session["event_id"] = json!(fixture_id(5));
    wrong_session["session_id"] = json!("another-session");
    wrong_session["payload"]["run_id"] = json!(fixture_id(6));
    let mut pending = context;
    pending["event_id"] = json!(fixture_id(7));
    pending["payload"]["run_id"] = json!(fixture_id(8));
    pending["payload"]["retrieval"]["event_id"] = json!(fixture_id(9));
    recall["event_id"] = json!(fixture_id(9));
    recall["payload"]["hits"][0]["mutation_event_id"] = json!(fixture_id(10));
    append(journal, 1, vec![recall]).await;
    append(journal, 2, vec![second_use, wrong_session, pending]).await;
}

async fn history(journal: &Journal) -> Value {
    let versions = journal.versions(READ, None).await.expect("read versions");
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
    let basic = journal
        .versions(READ, Some(BASIC))
        .await
        .expect("read Basic");
    let recall = journal
        .events(READ, Some((SOURCE, RECALL)), false)
        .await
        .expect("read original recall");
    let original = journal
        .run(READ, SOURCE, ORIGINAL_RUN)
        .await
        .expect("read original run");
    let rejected = journal
        .run(READ, SOURCE, &fixture_id(6))
        .await
        .expect("read unverified run");
    let pending = journal
        .run(READ, SOURCE, &fixture_id(8))
        .await
        .expect("read pending version");
    let uses = journal
        .memory_uses(READ, BASIC)
        .await
        .expect("read Basic uses");
    let observed_head = journal
        .observed_head(READ, BASIC)
        .await
        .expect("read current-state evidence");
    let first = journal
        .memory_use_page(READ, BASIC, Some(1), None)
        .await
        .expect("first use page");
    let next = journal
        .memory_use_page(
            READ,
            BASIC,
            None,
            Some(first.next_cursor.as_deref().expect("another use")),
        )
        .await
        .expect("second use page");
    assert_eq!(first.through, next.through);
    assert!(next.next_cursor.is_none());
    json!({
        "versions": versions, "events": events, "basic": basic, "recall": recall,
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
        "../../../tests/integration/journal/rebuild_version_projection.sql"
    ))
    .execute(&mut *transaction)
    .await
    .expect("replay retained mutation observations");
    sqlx::raw_sql(include_str!("../migrations/0003_verified_context_uses.sql"))
        .execute(&mut *transaction)
        .await
        .expect("recreate relationship view and indexes");
    sqlx::raw_sql(include_str!(
        "../migrations/0004_context_recall_positions.sql"
    ))
    .execute(&mut *transaction)
    .await
    .expect("restore recall positions");
    transaction.commit().await.expect("finish offline rebuild");
}

#[sqlx::test(migrations = false)]
#[ignore = "run tests/integration/journal/rebuild.sh for isolated PostgreSQL"]
async fn reconstructs_historical_versions_and_verified_uses(pool: PgPool) {
    let url = pool.connect_options().to_url_lossy();
    let journal = Journal::open(url.as_str(), INGEST.into(), READ.into())
        .await
        .expect("migrate");
    discard_projection(&pool).await;
    rebuild_projection(&pool).await;
    assert!(
        journal
            .versions(READ, None)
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
    let expected = history(&journal).await;
    assert_eq!(expected["versions"].as_array().expect("versions").len(), 3);
    assert_eq!(expected["basic"][0]["captured_by"], BASIC);
    assert_eq!(
        expected["observed_head"],
        json!({"status": "unknown", "reason": "unordered_writes"})
    );
    assert_eq!(
        expected["basic"][0]["text"],
        "Cedar account Maple uses the Basic plan."
    );
    assert_eq!(
        expected["recall"][0]["recall_versions"],
        json!([BASIC, null, BASIC])
    );
    assert_eq!(
        expected["original"]["context"]["retrieval"]["version_id"],
        BASIC
    );
    assert_eq!(
        expected["original"]["result"]["decision"]["reason"],
        "outside_plan"
    );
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
        assert!(
            journal
                .versions(READ, Some(BASIC))
                .await
                .expect("read discarded index")
                .is_empty()
        );
        assert!(matches!(
            journal.run(READ, SOURCE, ORIGINAL_RUN).await,
            Err(Error::Storage(_))
        ));
        assert_eq!(retained_evidence(&pool).await, raw);

        rebuild_projection(&pool).await;
        assert_eq!(retained_evidence(&pool).await, raw);
        assert_eq!(history(&journal).await, expected);
        for version in [PRO, SAME_TEXT] {
            assert!(
                journal
                    .memory_uses(READ, version)
                    .await
                    .expect("unused version")
                    .is_empty()
            );
        }
        assert!(matches!(
            journal.memory_uses(INGEST, BASIC).await,
            Err(Error::Unauthorized)
        ));
        assert!(matches!(
            journal.run(READ, "unknown-source", ORIGINAL_RUN).await,
            Err(Error::NotFound)
        ));
    }

    let page = journal
        .memory_use_page(READ, BASIC, Some(1), None)
        .await
        .expect("continue a valid use list");
    let reopened = Journal::open(url.as_str(), INGEST.into(), READ.into())
        .await
        .expect("reopen after maintenance");
    assert!(matches!(
        reopened
            .memory_use_page(READ, BASIC, None, page.next_cursor.as_deref())
            .await,
        Err(Error::InvalidCursor)
    ));
    assert_eq!(history(&reopened).await, expected);
}
