//! Analyst evidence admission and isolated Codex App Server execution.
//!
//! Evidence admission operates on local Journal observations. App Server
//! transport and process isolation have separate entry points.

mod app_server;
mod investigation;
mod runtime;

pub use app_server::{AppServer, AppServerError};
pub use investigation::Investigation;
pub use runtime::{AnalystOperation, AnalystRuntime, AnalystRuntimeError};
