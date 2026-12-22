//! Private MCP transport. A trusted launcher supplies one pre-admitted Finding.

use std::env;
use std::path::Path;

use memscope_server::InvestigationMcp;

/// Bind before accepting any messages. The peer cannot set the Finding or credentials.
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let finding = serde_json::from_str(&env::var("MEMSCOPE_INVESTIGATION")?)?;
    let registration = env::var_os("MEMSCOPE_NATIVE_REGISTRATION");
    let session = InvestigationMcp::open(
        finding,
        1,
        Path::new("memscope-capture.json"),
        registration.as_deref().map(Path::new),
    )
    .await?;
    session
        .serve(tokio::io::stdin(), tokio::io::stdout())
        .await?;
    Ok(())
}
