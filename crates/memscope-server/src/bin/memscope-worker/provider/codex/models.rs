//! Text models and efforts available to the current account.

use memscope_core::analyst::AppServer;
use memscope_protocol::operations::AccountModel;
use serde::Deserialize;
use serde_json::json;

/// Kimi aliases and efforts pinned in the dedicated provider configuration.
pub(super) fn kimi_models() -> Vec<AccountModel> {
    ["kimi-code/kimi-for-coding", "kimi-code/k3.1-pro"]
        .into_iter()
        .map(|model| AccountModel {
            model: model.to_owned(),
            label: if model.ends_with("k3.1-pro") {
                "Kimi K3.1 Pro".to_owned()
            } else {
                "Kimi K2.8 Preview".to_owned()
            },
            efforts: ["low", "high", "max"].map(str::to_owned).to_vec(),
            default_effort: "high".to_owned(),
        })
        .collect()
}

/// Advance the provider's cursor only for this short account discovery.
pub(super) async fn list_models<R, W>(
    rpc: &mut AppServer<R, W>,
) -> Result<Vec<AccountModel>, std::io::Error>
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
            .await
            .map_err(std::io::Error::other)?,
        )?;
        for model in page.data {
            if !model.supports_text() || models.iter().any(|known| known.model == model.model) {
                continue;
            }
            let choice = model.into_choice();
            if !choice.valid() {
                return Err(std::io::Error::other("invalid account model or effort"));
            }
            models.push(choice);
        }
        cursor = page.next_cursor;
        if cursor.is_none() {
            return Ok(models);
        }
    }
    Err(std::io::Error::other(
        "model catalog exceeded its page limit",
    ))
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
