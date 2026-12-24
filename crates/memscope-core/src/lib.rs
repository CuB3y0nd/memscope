//! Authorized operations on the observation Journal.
//!
//! [Journal] is the entry point for reading recorded evidence. Privileged
//! check administration, experiments and repairs use their own authority.
//! All transports delegate interpretation and persistence to this crate.

pub mod analyst;
pub mod checks;
pub mod evidence;
pub mod experiments;
pub mod journal;
pub mod memory;
pub mod operations;
pub mod repairs;

mod findings;
mod overview;

pub use findings::MemoryProtection;
pub use journal::{Error, Journal};
