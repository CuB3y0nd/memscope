//! Single-use Kimi Code turns. The guest carries neither owner credentials nor
//! a host command for serving tools.

use std::env;
use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};

use memscope_core::analyst::{AnalystRuntime, AnalystRuntimeError};
use memscope_protocol::operations::AccountModel;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use super::{ANALYST_INSTRUCTIONS, Failure, Review, Turn, relay::ProviderRelay};

const MAX_OUTPUT_PART: usize = 2 * 1024 * 1024;
const MAX_LOGIN: u64 = 64 * 1024;

/// Start the reserved role with its exact provider and Journal grant.
pub(super) async fn run(turn: Turn) -> Result<Value, Failure> {
    let prompt = turn.review.as_ref().map_or_else(
        || format!("Start with investigation_context. {ANALYST_INSTRUCTIONS}"),
        review_prompt,
    );
    let profile = turn.profile;
    let image = env::var("MEMSCOPE_KIMI_IMAGE")?;
    let runtime = AnalystRuntime::new(&image, turn.attempt)?;
    let login = read_login()?;
    let mut request = format!(
        "{}\n{}\n{}\n",
        profile.model,
        profile.reasoning,
        login.len()
    )
    .into_bytes();
    request.extend(login);
    request.extend(prompt.bytes());

    let mut relay = ProviderRelay::open(&["api.kimi.com"])?;
    let evidence = turn
        .investigation
        .map(|mcp| relay.expose(mcp).map(Path::to_path_buf))
        .transpose()?;
    let response = match runtime
        .run_kimi(&relay.provider, evidence.as_deref(), request, turn.deadline)
        .await
    {
        Ok(response) => response,
        Err(AnalystRuntimeError::Timeout) => return Ok(json!({ "status": "interrupted" })),
        Err(error) => return Err(error.into()),
    };
    let (events, wire) = split_response(&response)?;
    Ok(json!({ "events": events, "wire": wire }))
}

/// Aliases and efforts pinned by the dedicated Kimi configuration.
pub(super) fn catalog() -> Vec<AccountModel> {
    [
        ("kimi-code/kimi-for-coding", "Kimi K2.8 Preview"),
        ("kimi-code/k3.1-pro", "Kimi K3.1 Pro"),
    ]
    .into_iter()
    .map(|(model, label)| AccountModel {
        model: model.into(),
        label: label.into(),
        efforts: ["low", "high", "max"].map(str::to_owned).to_vec(),
        default_effort: "high".into(),
    })
    .collect()
}

/// Keep the role instructions and schema separate from captured evidence.
fn review_prompt(review: &Review) -> String {
    format!(
        "Approved instructions:\n{}\n\nRequired JSON response schema:\n{}\n\nBounded evidence payload (JSON):\n{}",
        review.instructions, review.schema, review.input,
    )
}

/// Hand the guest only the live access credential used by the pinned model API.
#[derive(Deserialize, Serialize)]
struct AccessToken {
    access_token: String,
    expires_at: f64,
    expires_in: u64,
    token_type: String,
    scope: String,
    #[serde(default, skip_deserializing)]
    refresh_token: String,
}

fn read_login() -> Result<Vec<u8>, Failure> {
    let home = env::var_os("KIMI_CODE_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".kimi-code")))
        .ok_or("Kimi Code OAuth login is unavailable")?;
    let path = home.join("credentials/kimi-code.json");
    if !path.symlink_metadata().is_ok_and(|meta| meta.is_file()) {
        return Err("Kimi Code OAuth login is unavailable".into());
    }
    let mut bytes = Vec::new();
    File::open(path)?
        .take(MAX_LOGIN + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() as u64 > MAX_LOGIN {
        return Err("Kimi Code OAuth login is oversized".into());
    }
    guest_login(&bytes)
}

/// Preserve the provider credential shape with an empty refresh token.
fn guest_login(bytes: &[u8]) -> Result<Vec<u8>, Failure> {
    let token: AccessToken =
        serde_json::from_slice(bytes).map_err(|_| "Kimi Code OAuth login has an invalid format")?;
    if token.access_token.is_empty() {
        return Err("Kimi Code access token is unavailable".into());
    }
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_secs_f64();
    if token.expires_at <= now {
        return Err("Kimi Code access expired; sign in again with kimi login".into());
    }
    Ok(serde_json::to_vec(&token)?)
}

/// Separate bounded event and usage streams from the fresh guest.
fn split_response(bytes: &[u8]) -> Result<(&str, &str), Failure> {
    let newline = bytes
        .iter()
        .position(|byte| *byte == b'\n')
        .filter(|index| *index <= 7)
        .ok_or("missing Kimi event length")?;
    let length = std::str::from_utf8(&bytes[..newline])?.parse::<usize>()?;
    let body = &bytes[newline + 1..];
    let (events, wire) = body
        .split_at_checked(length)
        .ok_or("incomplete Kimi response")?;
    if events.len() > MAX_OUTPUT_PART || wire.len() > MAX_OUTPUT_PART {
        return Err("oversized Kimi response".into());
    }
    Ok((std::str::from_utf8(events)?, std::str::from_utf8(wire)?))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn copies_access_without_refresh_or_other_account_data() {
        let login = json!({
            "access_token": "synthetic-access",
            "refresh_token": "synthetic-refresh",
            "expires_at": 4133980799_u64,
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": "",
            "another_account": "synthetic-private",
        });
        let encoded = guest_login(login.to_string().as_bytes()).unwrap();
        let guest: Value = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(guest["access_token"], "synthetic-access");
        assert_eq!(guest["refresh_token"], "");
        assert!(guest.get("another_account").is_none());
        let mut expired = login;
        expired["expires_at"] = json!(1);
        assert!(guest_login(expired.to_string().as_bytes()).is_err());
    }
}
