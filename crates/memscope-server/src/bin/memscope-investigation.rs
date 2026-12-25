//! Private MCP transport. A trusted launcher supplies one pre-admitted Finding.

use std::env;
use std::path::Path;

use memscope_server::InvestigationMcp;

/// Bind before accepting any messages. The peer cannot set the Finding or credentials.
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let finding = serde_json::from_str(&env::var("MEMSCOPE_INVESTIGATION")?)?;
    let round = env::var("MEMSCOPE_INVESTIGATION_ROUND")
        .ok()
        .map(|value| value.parse::<i16>())
        .transpose()?
        .unwrap_or(1);
    if !matches!(round, 1 | 2) {
        return Err("investigation round must be one or two".into());
    }
    let registration = env::var_os("MEMSCOPE_NATIVE_REGISTRATION");
    let session = InvestigationMcp::open(
        finding,
        round,
        Path::new("memscope-capture.json"),
        registration.as_deref().map(Path::new),
    )
    .await?;
    session
        .serve(tokio::io::stdin(), tokio::io::stdout())
        .await?;
    Ok(())
}
