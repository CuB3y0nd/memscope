//! MemScope executable.

mod fixture;
mod transport;

use std::env;
use std::error::Error;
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
        _ => {
            return Err(
                "usage: memscope-server serve | inspect-memory FIXTURE MEMORY_REF_JSON".into(),
            );
        }
    }
    Ok(())
}
