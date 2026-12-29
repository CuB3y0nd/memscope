//! Transport-neutral evidence, check and repair contracts.
//!
//! Import public types from the domain that owns their wire format. Each
//! module is independent of the storage engine and transport runtime.

mod decimal;

pub mod check;
pub mod context_repair;
pub mod coverage;
pub mod evidence;
pub mod experiment;
pub mod finding;
pub mod inspection;
pub mod investigation;
pub mod observation;
pub mod operations;
pub mod overview;
pub mod sdk;
