//! Exercise the App Server transport against independent stdio transcripts.

use std::time::Duration;

use memscope_core::analyst::{AppServer, AppServerError};
use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader, DuplexStream};
use tokio::time::{self, Instant};

/// Maximum size of a regular test frame, including the newline.
const FRAME_LIMIT: usize = 1024;
/// Time allowed for an operation on a test connection.
const TIMEOUT: Duration = Duration::from_secs(1);

/// App Server connection backed by an in-memory transfer.
type TestClient = AppServer<tokio::io::ReadHalf<DuplexStream>, tokio::io::WriteHalf<DuplexStream>>;

/// Connect to an in-memory stream with the same read and write interface as stdio.
fn connect() -> (TestClient, DuplexStream) {
    let (transport, peer) = tokio::io::duplex(FRAME_LIMIT * 2);
    let (input, output) = tokio::io::split(transport);
    let mut client = AppServer::new(input, output, TIMEOUT, FRAME_LIMIT);
    client.on_notification(|method, _| matches!(method, "thread/status/changed" | "thread/closed"));
    (client, peer)
}

#[tokio::test]
async fn reads_a_matching_reply_after_a_notification() {
    let (mut client, peer) = connect();
    let server = tokio::spawn(async move {
        let mut peer = BufReader::new(peer);
        let mut request = String::new();
        peer.read_line(&mut request).await.unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&request).unwrap(),
            json!({"id": 1, "method": "account/read", "params": {}})
        );
        peer.write_all(b"{\"method\":\"thread/status/changed\",\"params\":{}}\n{\"id\":1,\"result\":{\"account\":null}}\n")
            .await
            .unwrap();
    });
    assert_eq!(
        client.request("account/read", &json!({})).await.unwrap(),
        json!({"account": null})
    );
    server.await.unwrap();
}

#[tokio::test]
async fn rejects_the_wrong_reply_and_invalidates_the_connection() {
    let (mut client, mut peer) = connect();
    peer.write_all(b"{\"id\":2,\"result\":{}}\n").await.unwrap();

    let result = client.request("account/read", &json!({})).await;

    assert!(matches!(
        result,
        Err(AppServerError::ReplyId {
            expected: 1,
            received: 2
        })
    ));
    assert!(matches!(
        client.request("account/read", &json!({})).await,
        Err(AppServerError::Closed)
    ));
}

#[tokio::test]
async fn rejects_requests_for_client_actions() {
    let (mut client, mut peer) = connect();
    peer.write_all(b"{\"id\":1,\"method\":\"item/commandExecution/requestApproval\"}\n")
        .await
        .unwrap();

    assert!(matches!(
        client.request("account/read", &json!({})).await,
        Err(AppServerError::ServerRequest)
    ));
}

#[tokio::test]
async fn receives_valid_rpc_rejections_without_losing_the_connection() {
    let (mut client, peer) = connect();
    let server = tokio::spawn(async move {
        let mut peer = BufReader::new(peer);
        let mut request = String::new();
        peer.read_line(&mut request).await.unwrap();
        peer.write_all(b"{\"id\":1,\"error\":{\"code\":-32601,\"message\":\"Missing method\"}}\n")
            .await
            .unwrap();
        request.clear();
        peer.read_line(&mut request).await.unwrap();
        assert_eq!(serde_json::from_str::<Value>(&request).unwrap()["id"], 2);
        peer.write_all(b"{\"id\":2,\"result\":null}\n")
            .await
            .unwrap();
    });

    assert!(matches!(
        client.request("mcpServer/tool/call", &json!({})).await,
        Err(AppServerError::Rejected { code: -32601 })
    ));
    assert_eq!(
        client.request("account/read", &json!({})).await.unwrap(),
        Value::Null
    );
    server.await.unwrap();
}

#[tokio::test]
async fn finishes_only_after_the_peer_sees_eof() {
    let (client, mut peer) = connect();
    let server = tokio::spawn(async move {
        let mut request = Vec::new();
        peer.read_to_end(&mut request).await.unwrap();
        assert!(request.is_empty());
        peer.write_all(b"{\"method\":\"thread/closed\"}\n")
            .await
            .unwrap();
    });

    client.finish().await.unwrap();
    server.await.unwrap();
}

#[tokio::test]
async fn rejects_bad_frames_and_unsolicited_replies_after_the_final_reply() {
    let oversized = vec![b' '; FRAME_LIMIT + 1];
    let cases: [(&[u8], AppServerError); 5] = [
        (
            b"{\n",
            AppServerError::Json(serde_json::from_str::<Value>("{").unwrap_err()),
        ),
        (b"[]\n", AppServerError::InvalidMessage),
        (&oversized, AppServerError::FrameTooLarge),
        (
            b"{\"method\":\"thread/closed\"}",
            AppServerError::TruncatedFrame,
        ),
        (
            b"{\"id\":2,\"result\":{}}\n",
            AppServerError::UnsolicitedReply,
        ),
    ];
    for (frame, expected) in cases {
        let (mut client, mut peer) = connect();
        peer.write_all(b"{\"id\":1,\"result\":{}}\n").await.unwrap();
        peer.write_all(frame).await.unwrap();
        peer.shutdown().await.unwrap();

        client.request("account/read", &json!({})).await.unwrap();

        let error = client.finish().await.unwrap_err();
        assert_eq!(
            std::mem::discriminant(&error),
            std::mem::discriminant(&expected),
            "{error}"
        );
    }
}

#[tokio::test]
async fn rejects_eof_before_a_reply() {
    let (mut client, mut peer) = connect();
    peer.shutdown().await.unwrap();

    assert!(matches!(
        client.request("account/read", &json!({})).await,
        Err(AppServerError::UnexpectedEof)
    ));
}

#[tokio::test(start_paused = true)]
async fn continuing_notifications_do_not_renew_the_reply_deadline() {
    let (mut client, mut peer) = connect();
    let server = tokio::spawn(async move {
        for _ in 0..20 {
            time::sleep(TIMEOUT / 10).await;
            peer.write_all(b"{\"method\":\"thread/status/changed\"}\n")
                .await
                .unwrap();
        }
        peer.write_all(b"{\"id\":1,\"result\":{}}\n").await.unwrap();
    });
    let started = Instant::now();

    assert!(matches!(
        client.request("account/read", &json!({})).await,
        Err(AppServerError::Timeout)
    ));
    assert!(started.elapsed() < TIMEOUT + TIMEOUT / 10);
    server.abort();
}

#[tokio::test(start_paused = true)]
async fn the_write_and_shutdown_deadlines_cover_unresponsive_peers() {
    let (transport, peer) = tokio::io::duplex(1);
    let (input, output) = tokio::io::split(transport);
    let mut client = AppServer::new(input, output, TIMEOUT, FRAME_LIMIT);
    assert!(matches!(
        client.request("account/read", &json!({})).await,
        Err(AppServerError::Timeout)
    ));
    drop(peer);

    let (client, peer) = connect();
    assert!(matches!(
        client.finish().await,
        Err(AppServerError::Timeout)
    ));
    drop(peer);
}

#[tokio::test]
async fn cannot_reuse_a_connection_with_a_cancelled_request() {
    let (mut client, mut peer) = connect();
    tokio::select! {
        reply = client.request("account/read", &Value::Null) => panic!("{reply:?}"),
        byte = peer.read_u8() => assert_eq!(byte.unwrap(), b'{'),
    }

    assert!(matches!(
        client.notify("initialized", &Value::Null).await,
        Err(AppServerError::Closed)
    ));
}

#[tokio::test]
async fn includes_the_delimiter_in_the_frame_limit() {
    let (mut client, mut peer) = connect();
    let mut frame = b"{\"id\":1,\"result\":{}}".to_vec();
    frame.resize(FRAME_LIMIT - 1, b' ');
    frame.push(b'\n');
    peer.write_all(&frame).await.unwrap();

    assert_eq!(
        client.request("account/read", &json!({})).await.unwrap(),
        json!({})
    );

    frame[FRAME_LIMIT - 1] = b' ';
    peer.write_all(&frame).await.unwrap();
    assert!(matches!(
        client.finish().await,
        Err(AppServerError::FrameTooLarge)
    ));
}

#[tokio::test]
async fn dispatches_interleaved_and_final_notifications_in_order() {
    let (mut client, mut peer) = connect();
    let (send, mut messages) = tokio::sync::mpsc::channel(2);
    client.on_notification(move |method, params| {
        send.try_send((method.to_owned(), params.cloned())).is_ok()
    });
    peer.write_all(b"{\"method\":\"turn/completed\",\"params\":{\"status\":\"interrupted\"}}\n{\"id\":1,\"result\":{}}\n{\"method\":\"thread/closed\"}\n").await.unwrap();
    peer.shutdown().await.unwrap();
    client.request("test", &json!({})).await.unwrap();
    client.finish().await.unwrap();
    assert_eq!(
        messages.try_recv().unwrap(),
        (
            "turn/completed".into(),
            Some(json!({"status": "interrupted"}))
        )
    );
    assert_eq!(messages.try_recv().unwrap(), ("thread/closed".into(), None));
}

#[tokio::test]
async fn stops_dispatch_if_a_quota_update_cannot_be_processed() {
    let (mut client, mut peer) = connect();
    client.on_notification(|method, _| method != "account/rateLimits/updated");
    peer.write_all(b"{\"method\":\"account/rateLimits/updated\"}\n{\"id\":1,\"result\":{}}\n")
        .await
        .unwrap();
    assert!(matches!(
        client.request("test", &json!({})).await,
        Err(AppServerError::UnhandledNotification)
    ));
    assert!(matches!(
        client.request("test", &json!({})).await,
        Err(AppServerError::Closed)
    ));
}

#[tokio::test]
async fn interrupt_preserves_the_partial_notification_in_flight() {
    let (mut client, mut peer) = connect();
    peer.write_all(br#"{"method":"thread/"#).await.unwrap();
    assert!(
        time::timeout(Duration::from_millis(15), client.next_event())
            .await
            .is_err()
    );
    let server = tokio::spawn(async move {
        let mut peer = BufReader::new(peer);
        let mut line = String::new();
        peer.read_line(&mut line).await.unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&line).unwrap()["method"],
            "turn/interrupt"
        );
        peer.write_all(b"status/changed\",\"params\":{}}\n{\"id\":1,\"result\":{}}\n")
            .await
            .unwrap();
    });
    client
        .request("turn/interrupt", &json!({"threadId":"one","turnId":"two"}))
        .await
        .unwrap();
    server.await.unwrap();
}

#[tokio::test]
async fn answers_only_a_live_tool_call_and_preserves_the_peer_id() {
    let (mut client, mut peer) = connect();
    let call = json!({"id":0,"method":"item/tool/call","params":{"tool":"investigation_context"}});
    peer.write_all(format!("{call}\n").as_bytes())
        .await
        .unwrap();
    let request = client.next_event().await.unwrap().unwrap();
    assert_eq!(request.params, call["params"]);
    request.reply(json!({"success":true})).await.unwrap();
    let mut line = String::new();
    BufReader::new(&mut peer)
        .read_line(&mut line)
        .await
        .unwrap();
    assert_eq!(
        serde_json::from_str::<Value>(&line).unwrap(),
        json!({"id":0,"result":{"success":true}})
    );
    peer.write_all(format!("{call}\n").as_bytes())
        .await
        .unwrap();
    assert!(matches!(
        client.request("thread/start", &json!({})).await,
        Err(AppServerError::ServerRequest)
    ));
}

#[tokio::test]
async fn unsupported_authority_requests_close_the_active_turn() {
    let (mut client, mut peer) = connect();
    peer.write_all(
        b"{\"method\":\"item/commandExecution/requestApproval\",\"id\":5,\"params\":{}}\n",
    )
    .await
    .unwrap();
    assert!(matches!(
        client.next_event().await,
        Err(AppServerError::ServerRequest)
    ));
    assert!(matches!(
        client.next_event().await,
        Err(AppServerError::Closed)
    ));
}
