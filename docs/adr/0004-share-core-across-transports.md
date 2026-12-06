# Share Core operations across HTTP and MCP

Human and AI investigations depend on the same interpretation of evidence, coverage, and authorization. Keep versioned wire types in a transport-neutral protocol crate, and route HTTP and MCP through one Rust Core that owns authorization, queries, and business operations. Shared cross-language fixtures verify how Rust, Python, and TypeScript encode, validate, and interpret the public contract.

The HTTP API path, event schema, and database migration revisions track different contracts. During development, keep the HTTP API under `/v1` and the event envelope at `schema_version: 1`. Update affected producers, readers, and fixtures together. Adjust initial PostgreSQL migrations in place and recreate development databases when their schema changes. After the first release, use explicit compatibility and migration rules for published contracts.

Public references preserve the scope and meaning of the evidence they identify regardless of the underlying storage layout. Encode 64-bit counters and positions as decimal strings in JSON so JavaScript clients can preserve their exact values.
