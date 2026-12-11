//! Immutable memory versions, native write evidence and verified snapshots.

mod search;
mod snapshots;
pub(super) mod transitions;
mod versions;

pub use snapshots::{SnapshotError, import_snapshot};
pub use transitions::NativeWriteScope;
pub use versions::{HeadUncertainty, ObservedHead, ObservedVersion, VerifiedSnapshot};
