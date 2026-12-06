# Observe existing Target operations

Native retrieval can update the state that drives later retrieval. Capture evidence at existing Target operation boundaries, enqueue bounded immutable snapshots without waiting, and serve investigative reads from the Journal. This keeps the collector off the synchronous business path and makes coverage a property of each piece of evidence.

Best-effort capture can miss the interval between a native commit and event delivery. A future Audit Mode needs a verified transactional outbox, committed change stream, or equivalent native capture contract for its declared scope. The MVP uses Observability Mode.
