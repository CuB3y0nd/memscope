//! MemScope executable.

mod cli;
mod snapshot;
mod spec;
mod write_registration;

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
