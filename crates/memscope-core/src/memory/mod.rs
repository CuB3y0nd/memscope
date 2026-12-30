//! Immutable memory versions, native write evidence and verified snapshots.

mod history;
mod lineage;
mod search;
mod snapshots;
pub(super) mod transitions;
mod versions;

pub use lineage::VersionLineage;
pub use snapshots::{SnapshotError, import_snapshot};
pub use versions::{HeadUncertainty, ObservedHead, ObservedVersion, VerifiedSnapshot};
