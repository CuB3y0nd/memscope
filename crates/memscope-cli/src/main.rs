//! MemScope executable.

mod commands;

use std::process::ExitCode;

/// Run the selected command and report operational errors on standard error.
fn main() -> ExitCode {
    match commands::run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
