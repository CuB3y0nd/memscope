//! Host-side Codex App Server transport and isolated runtime.
//!
//! The caller supplies an already connected transport and owns process lifetime
//! and runtime isolation. This module receives no Journal or provider credentials.

mod app_server;
mod runtime;

pub use app_server::{AppServer, AppServerError};
pub use runtime::{AnalystOperation, AnalystRuntime, AnalystRuntimeError};
