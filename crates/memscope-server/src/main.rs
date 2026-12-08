//! MemScope executable.

mod fixture;
mod transport;

use std::env;
use std::error::Error;
use std::fs::File;
use std::io::Read;
use std::process::ExitCode;

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    match args.as_slice() {
        [] => println!("{} {}", env!("CARGO_PKG_NAME"), env!("CARGO_PKG_VERSION")),
        [command, path, reference] if command == "inspect-memory" => {
            let reference = reference.to_str().ok_or("MemoryRef must be UTF-8 JSON")?;
            fixture::inspect_memory(path.as_ref(), reference)?;
        }
        [command] if command == "serve" => {
            tokio::runtime::Runtime::new()?.block_on(transport::serve())?;
        }
        [command, manifest, artifact_directory] if command == "import-snapshot" => {
            let mut input = File::open(manifest)?.take(64 * 1024 + 1);
            let mut bytes = Vec::new();
            input.read_to_end(&mut bytes)?;
            if bytes.len() > 64 * 1024 {
                return Err("snapshot manifest exceeds 64 KiB".into());
            }
            let receipt =
                tokio::runtime::Runtime::new()?.block_on(memscope_core::import_snapshot(
                    &env::var("DATABASE_URL")?,
                    serde_json::from_slice(&bytes)?,
                    artifact_directory.as_ref(),
                ))?;
            println!("{}", serde_json::to_string(&receipt)?);
        }
        _ => {
            return Err(
                "usage: memscope-server serve | inspect-memory FIXTURE MEMORY_REF_JSON | import-snapshot MANIFEST ARTIFACT_DIRECTORY".into(),
            );
        }
    }
    Ok(())
}
