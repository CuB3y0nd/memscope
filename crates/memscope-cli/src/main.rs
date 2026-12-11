//! MemScope executable.

mod cli;
mod native_write_scope;
mod snapshot;
mod spec_cli;

use std::process::ExitCode;

/// Run the selected command and report operational errors on standard error.
fn main() -> ExitCode {
    match cli::run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
