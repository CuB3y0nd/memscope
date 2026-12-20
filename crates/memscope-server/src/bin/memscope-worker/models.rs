//! Read account capabilities without opening a thread or sending evidence.

use std::process::Stdio;
use std::time::Duration;

use memscope_core::{analyst::AppServer, operations};
use memscope_protocol::operations::AccountModel;
use serde::Deserialize;
use serde_json::{Value, json};
use tokio::process::Command;

use super::Failure;

/// Publish only model capabilities. Account data and auth stay local to discovery.
pub(super) async fn refresh(database: &str) -> Result<Value, Failure> {
    let result = tokio::time::timeout(Duration::from_secs(15), account_models()).await;
    let models = match result {
        Ok(Ok(models)) => models,
        _ => Vec::new(),
    };
    operations::store_models(database, &models).await?;
    Ok(json!({"count": models.len()}))
}

/// Reuse the bounded RPC transport for the same provider used by subscription turns.
async fn account_models() -> Result<Vec<AccountModel>, Failure> {
    let mut child = Command::new("codex")
        .args([
            "app-server",
            "--listen",
            "stdio://",
            "-c",
            "model_provider=\"openai\"",
        ])
        .env_remove("DATABASE_URL")
        .current_dir(std::env::temp_dir())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .kill_on_drop(true)
        .spawn()?;
    let mut rpc = AppServer::new(
        child.stdout.take().ok_or("missing App Server output")?,
        child.stdin.take().ok_or("missing App Server input")?,
        Duration::from_secs(5),
        512 * 1024,
    );
    // Account notifications are observed only as transport frames and never retained.
    rpc.on_notification(|_, _| true);
    rpc.request(
        "initialize",
        &json!({"clientInfo":{"name":"codex_cli_rs","version":env!("CARGO_PKG_VERSION")}}),
    )
    .await?;
    rpc.notify("initialized", &json!({})).await?;
    let account = rpc
        .request("account/read", &json!({"refreshToken": false}))
        .await?;
    let models = if account["account"]["type"] == "chatgpt" {
        list_models(&mut rpc).await?
    } else {
        Vec::new()
    };
    rpc.finish().await?;
    child.wait().await?;
    Ok(models)
}

/// Advance the provider's cursor only for this short account discovery.
async fn list_models<R, W>(rpc: &mut AppServer<R, W>) -> Result<Vec<AccountModel>, Failure>
where
    R: tokio::io::AsyncRead + Unpin,
    W: tokio::io::AsyncWrite + Unpin,
{
    let mut cursor = None;
    let mut models: Vec<AccountModel> = Vec::new();
    for _ in 0..10 {
        let page: Page = serde_json::from_value(
            rpc.request(
                "model/list",
                &json!({"includeHidden": false, "limit": 100, "cursor": cursor}),
            )
            .await?,
        )?;
        for model in page.data {
            if !model.supports_text() || models.iter().any(|known| known.model == model.model) {
                continue;
            }
            let choice = model.into_choice();
            if !choice.valid() {
                return Err("invalid account model or effort".into());
            }
            models.push(choice);
        }
        cursor = page.next_cursor;
        if cursor.is_none() {
            return Ok(models);
        }
    }
    Err("model catalog exceeded its page limit".into())
}

/// One page of the Codex picker, with provider-only metadata omitted.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Page {
    /// Models in the provider's preferred order.
    data: Vec<Model>,
    /// Opaque continuation for the same picker.
    next_cursor: Option<String>,
}

/// Fields required to render and validate a Codex picker choice.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Model {
    /// Exact dispatch identifier.
    model: String,
    /// Human-readable model name.
    display_name: String,
    /// Exclude provider-hidden entries even if returned.
    hidden: bool,
    /// Missing modalities imply text support in the App Server protocol.
    input_modalities: Option<Vec<String>>,
    /// Reasoning effort suggestions from the provider, in picker order.
    supported_reasoning_efforts: Vec<Effort>,
    /// Provider's suggested effort.
    default_reasoning_effort: Option<String>,
}

/// A setting in the provider's supported-effort list.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Effort {
    /// Configuration identifier sent back unchanged.
    reasoning_effort: String,
}

impl Model {
    /// Keep the account's visible choices that can read text evidence.
    fn supports_text(&self) -> bool {
        !self.hidden
            && self
                .input_modalities
                .as_ref()
                .is_none_or(|values| values.iter().any(|value| value == "text"))
    }

    /// Give models without a reasoning setting an empty optional selection.
    fn into_choice(self) -> AccountModel {
        let efforts: Vec<_> = self
            .supported_reasoning_efforts
            .into_iter()
            .map(|value| value.reasoning_effort)
            .collect();
        let default_effort = self
            .default_reasoning_effort
            .filter(|value| efforts.contains(value))
            .or_else(|| efforts.first().cloned())
            .unwrap_or_default();
        AccountModel {
            model: self.model,
            label: self.display_name,
            efforts,
            default_effort,
        }
    }
}
