//! Runtime assembly and HTTP and MCP transports for the local Workbench.

mod runtime;
mod transport;

pub use runtime::{serve, serve_analyst_evidence};
