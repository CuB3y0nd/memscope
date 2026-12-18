//! Verify that intake and the continuous consumer recover independently.

use std::time::{Duration, Instant};

use memscope_core::Journal;
use memscope_protocol::check::ApproveRegisteredCheck;
use memscope_protocol::observation::EventBatch;
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};
use tokio::time;
use uuid::Uuid;

use super::{EXECUTION_SOURCE, EXECUTION_TOKEN, INGEST, READ, SOURCE, append, sources};

/// A hot execution source and a quieter backend share a single knowledge cursor.
async fn burst(journal: &Journal, first: usize, latency: &mut Vec<Duration>) {
    for batch in first..first + 10 {
        let tasks: Vec<Value> = (0..45)
            .map(|slot| {
                let outcome = if slot == 0 { "failed" } else { "completed" };
                json!({
                    "event_id": Uuid::new_v4(),
                    "run_id": Uuid::new_v4(),
                    "session_id": "ordinary-task",
                    "producer_id": "7c3adfa1-0ac3-438d-9e72-b196a1b41e34",
                    "producer_epoch": "ed4b0fcf-f064-4cf7-a07d-8d727d617306",
                    "payload": { "kind":"task_result", "outcome":outcome }
                })
            })
            .collect();
        for events in tasks.chunks(30) {
            let started = Instant::now();
            append(journal, EXECUTION_TOKEN, events.to_vec()).await;
            latency.push(started.elapsed());
        }

        let writes = (0..5).map(|slot| json!({
            "event_id": Uuid::new_v4(),
            "operation_id": Uuid::new_v4(),
            "session_id": "maintenance",
            "producer_id": "4647d3cb-b76f-4a1e-8a91-014a07154dd5",
            "producer_epoch": "917364ea-969b-4a9b-be9c-f627a148b481",
            "payload":{"kind":"mutation","change":"write","native_id":format!("record-{batch}-{slot}"),"text":"Routine update"}
        })).collect::<Vec<_>>();
        let started = Instant::now();
        append(journal, INGEST, writes).await;
        latency.push(started.elapsed());
    }
}

/// Read committed work from an independent connection. A killed worker may
/// lose an in-flight transaction but cannot advance over an unchecked subject.
async fn wait_for(pool: &PgPool, at_least: i64) {
    time::timeout(Duration::from_secs(90), async {
        loop {
            let checked = sqlx::query_scalar::<_, i64>(
                "SELECT count(*) FROM check_attempts WHERE result IS NOT NULL",
            )
            .fetch_one(pool)
            .await
            .unwrap();
            if checked >= at_least {
                return;
            }
            time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .expect("the consumer should drain queued checks");
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn resumes_pending_work_and_keeps_gaps_visible_after_a_burst(pool: PgPool) {
    let url = pool.connect_options().to_url_lossy();
    let journal = Journal::open(url.as_str(), sources(SOURCE, EXECUTION_SOURCE), READ.into())
        .await
        .unwrap();
    let approval: ApproveRegisteredCheck = serde_json::from_value(json!({
        "request_id":Uuid::new_v4(),"name":"Task outcome",
        "source_id":EXECUTION_SOURCE, "preset":"task_completion",
        "mode":"continuous","question":{"kind":"preset"},
        "attestation_allowed":false,"empty_reference_allowed":false,
        "fact_supply_verified":false,"private":false,
        "investigation":{"trigger":"manual","initial_evidence":[]}
    }))
    .unwrap();
    journal
        .approve_registered_check(READ, approval)
        .await
        .unwrap();
    let gap: EventBatch = serde_json::from_value(json!({
        "schema_version":1, "events":[], "gaps":[{
            "gap_id":Uuid::new_v4(),"producer_id":"4647d3cb-b76f-4a1e-8a91-014a07154dd5",
            "producer_epoch":"917364ea-969b-4a9b-be9c-f627a148b481",
            "first_sequence":"1","last_sequence":"2","reason":"capture_failed"
        }]
    }))
    .unwrap();
    journal.append(INGEST, gap).await.unwrap();
    let mut latency = Vec::new();
    let intake = Instant::now();
    burst(&journal, 0, &mut latency).await;
    let elapsed = intake.elapsed();
    let counts = sqlx::query_as::<_, (i64, i64)>(
        "SELECT (SELECT count(*) FROM journal_events), (SELECT count(*) FROM check_attempts)",
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    assert_eq!(counts, (500, 0));

    let consumer = || {
        let clone = journal.clone();
        tokio::spawn(async move { clone.watch_continuous_checks().await })
    };
    let first = consumer();
    wait_for(&pool, 8).await;
    first.abort();
    let _ = first.await;

    let restart = Instant::now();
    let second = consumer();
    burst(&journal, 10, &mut latency).await;
    let drain = Instant::now();
    wait_for(&pool, 900).await;
    second.abort();
    let _ = second.await;
    let completed = sqlx::query_as::<_, (i64, i64, i64, i64, i64)>(
        "SELECT (SELECT count(*) FROM journal_events),
                (SELECT count(DISTINCT event_id) FROM check_registrations),
                (SELECT count(*) FROM check_attempts),
                (SELECT count(*) FROM public_finding_revisions),
                (SELECT count(*) FROM journal_capture_gaps)",
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    assert_eq!(completed, (1000, 900, 900, 20, 1));
    assert_eq!(journal.findings(READ).await.unwrap().findings.len(), 20);
    latency.sort_unstable();
    eprintln!(
        "1,000 events, 900 distinct checks, 20 Findings, 1 retained gap. First burst {elapsed:?}, append P50 {:?}, P95 {:?}, worst {:?}, restart {:?}, drain after last append {:?}",
        latency[latency.len().div_ceil(2) - 1],
        latency[(95 * latency.len()).div_ceil(100) - 1],
        latency.last().unwrap(),
        restart.elapsed(),
        drain.elapsed()
    );
}
