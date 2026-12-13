//! References and portable representations for retained evidence.

mod content;
mod position;
mod reference;
mod search;
mod snapshot;

pub use content::{ContentField, ContentManifest, ContentPart, ContentRecord};
pub use position::JournalPosition;
pub(crate) use position::parse_nonnegative_bigint;
pub use reference::{EventRef, Generation, MemoryKey, MemoryRef, NativeKey};
pub use search::{MemorySearch, MemorySearchHit, MemorySearchResults};
pub use snapshot::{
    SnapshotArtifact, SnapshotBasis, SnapshotManifest, SnapshotReadback, SnapshotRecord,
};
