//! Exercise task correlation at the PostgreSQL boundary with controlled event ordering.

use memscope_protocol::EventRef;
use serde_json::{Value, json};
use sqlx::{PgConnection, PgPool};
use uuid::Uuid;

use super::correlated_start;

/// Write only the columns needed for the correlation query.
async fn event(
    tx: &mut PgConnection,
    run: Uuid,
    session: &str,
    position: i64,
    sequence: i64,
    payload: &Value,
) -> EventRef {
    let event = EventRef {
        source_id: "execution".into(),
        event_id: Uuid::new_v4().to_string(),
    };
    sqlx::query("INSERT INTO run_bindings VALUES ($1, $2) ON CONFLICT DO NOTHING")
        .bind(run.to_string())
        .bind(session)
        .execute(&mut *tx)
        .await
        .unwrap();
    sqlx::query(
        "INSERT INTO journal_events (source_id, event_id, position, observation)
         VALUES ($1, $2, $3, $4)",
    )
    .bind(&event.source_id)
    .bind(&event.event_id)
    .bind(position)
    .bind(json!({
        "run_id": run,
        "session_id": session,
        "producer_id": "fixture-producer",
        "producer_epoch": "fixture-epoch",
        "sequence": sequence.to_string(),
        "payload": payload
    }))
    .execute(tx)
    .await
    .unwrap();
    event
}

#[sqlx::test]
#[ignore = "requires a disposable PostgreSQL server"]
async fn correlates_one_root_with_native_order_and_complete_input(pool: PgPool) {
    let mut tx = pool.begin().await.unwrap();
    sqlx::query("INSERT INTO journal_sources (kind, source_id) VALUES ('execution', 'execution')")
        .execute(&mut *tx)
        .await
        .unwrap();
    let start_input = |text: &str| json!({"kind": "task_started", "input": {"status": "available", "text": text}});
    let result = json!({"kind": "task_result", "outcome": "completed"});
    let current = Uuid::new_v4();
    let input = start_input(r#"{"request_id":"admitted"}"#);
    let start = event(&mut tx, current, "session", 1, 1, &input).await;
    let terminal = event(&mut tx, current, "session", 2, 2, &result).await;
    let matched = correlated_start(&mut tx, &terminal, 0, 2, true)
        .await
        .unwrap()
        .unwrap();
    assert_eq!(matched.event_id, start.event_id);
    assert_eq!(matched.position, 1);
    assert_eq!(matched.input["request_id"], "admitted");
    assert_eq!(matched.producer_id, "fixture-producer");
    assert_eq!(matched.producer_epoch, "fixture-epoch");
    assert_eq!((matched.start_sequence, matched.terminal_sequence), (1, 2));
    assert!(
        correlated_start(&mut tx, &terminal, 1, 2, true)
            .await
            .unwrap()
            .is_none()
    );
    assert!(
        correlated_start(&mut tx, &terminal, 0, 1, true)
            .await
            .unwrap()
            .is_none()
    );

    event(&mut tx, Uuid::new_v4(), "sibling", 3, 3, &input).await;
    assert!(
        correlated_start(&mut tx, &terminal, 0, 3, true)
            .await
            .unwrap()
            .is_none()
    );
    assert!(
        correlated_start(&mut tx, &terminal, 0, 3, false)
            .await
            .unwrap()
            .is_some()
    );

    let reversed = Uuid::new_v4();
    event(&mut tx, reversed, "reversed", 4, 5, &input).await;
    let reversed_terminal = event(&mut tx, reversed, "reversed", 5, 4, &result).await;
    assert!(
        correlated_start(&mut tx, &reversed_terminal, 3, 5, true)
            .await
            .unwrap()
            .is_none()
    );

    let ambiguous = Uuid::new_v4();
    let duplicate = start_input(r#"{"request_id":"admitted","request_id":"other"}"#);
    event(&mut tx, ambiguous, "duplicate-keys", 6, 6, &duplicate).await;
    let ambiguous_terminal = event(&mut tx, ambiguous, "duplicate-keys", 7, 7, &result).await;
    assert!(
        correlated_start(&mut tx, &ambiguous_terminal, 5, 7, true)
            .await
            .unwrap()
            .is_none()
    );
}
