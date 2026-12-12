# Keep immutable observations and rebuildable indexes in PostgreSQL

An investigation must retain the specific version a task actually retrieved after the Target changes. Store immutable observations and versions, explicit reference bindings, and rebuildable direct-link and usage indexes in PostgreSQL. One persistence boundary keeps access, retention, deletion, and per-consumer progress consistent.

Commit observations, verified state evidence, content ownership, and pending references together. A bounded consumer records direct links, usage and downstream work with its checkpoint in a separate transaction. Keep prior checks tied to their actual resolved evidence so late observations and index rebuilds leave the earlier conclusion intact.

Keep the native head conservative. Verified native ordering or a qualified state observation establishes its scope, with gaps and conflicts represented explicitly. Journal positions order committed evidence for paging and background processing. Preserve original session time, observed creation and modification time, native occurrence time, capture and receipt time, and independently effective business time as different values. The analysis can use source session time as replay context when the Target supports it.

Journal positions bound observations. Independent input and historical permission records can change at the same Journal position. Preserve their exact revisions with each check. Keep their approval and source evidence under the same ownership and retention contract as rule source, observations, and results.

Tie content access to the authorized parent and actual field. Retention can end access to content while permitted reference structure remains. Reapply current revocation and deletion constraints during backup restoration and use a fresh restore generation for continuations. Keep executable native baselines separate from observed state snapshots. [Experiments and repair ADR](0003-isolate-experiments-and-authorize-native-repair.md)
