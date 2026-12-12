//! Verifies observable behavior at the public command line.

mod arguments;
mod formatting;
mod manifests;

use std::process::{Command, Output};

fn invoke(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_memscope"))
        .args(args)
        .env_remove("DATABASE_URL")
        .output()
        .expect("run memscope")
}
