//! PostgreSQL integration checks for Journal delivery and recovery.

mod capture_reconciliation;
mod continuous;
mod investigation;
mod rebuild;

use memscope_core::Journal;
use memscope_core::journal::{CaptureSource, CaptureSources};
use memscope_protocol::observation::EventBatch;
use serde_json::{Value, json};

const INGEST: &str = "rebuild-test-ingest-credential";
const EXECUTION_TOKEN: &str = "rebuild-test-execution-credential";
const READ: &str = "rebuild-test-read-credential";
const SOURCE: &str = "contract-source";
const EXECUTION_SOURCE: &str = "execution-source";

fn sources(backend: &str, execution: &str) -> CaptureSources {
    CaptureSources {
        sdk: None,
        execution_capture: memscope_protocol::sdk::ExecutionCapture {
            input: true,
            output: true,
            request: true,
        },
        native_write_scope: Some(
            serde_json::from_str(include_str!(
                "../../../../tests/contracts/registration/revision-scope.json"
            ))
            .unwrap(),
        ),
        execution_authentication: None,
        complete_context_mapping: false,
        backend_profile: Some(
            serde_json::from_value(json!({
                "adapter":"contract","version":"1","configuration":{},
                "observations":["write","recall","recall_revision"]
            }))
            .unwrap(),
        ),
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
