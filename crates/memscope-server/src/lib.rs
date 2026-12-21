//! Runtime assembly and HTTP and MCP transports for the local Workbench.

mod runtime;
mod transport;

pub use runtime::serve;
pub use transport::{InvestigationBridge, InvestigationMcp};
