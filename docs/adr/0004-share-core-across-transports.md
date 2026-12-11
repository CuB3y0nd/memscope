# Share Core operations across transports

Human and AI investigators depend on the same evidence interpretation, coverage, and authorization. Keep shared types in a transport-neutral protocol crate and route browser HTTP, Model Context Protocol (MCP), and administrative commands through the Rust Core. Core owns rights and evidence semantics. MCP exposes the bounded investigation operations. The separately authorized native repair entry point receives approved data from Core.

Keep the HTTP API at `/v1` and the event envelope at `schema_version: 1` during development. Database migrations track a separate contract. Change Rust, Python, TypeScript, schema, and shared fixtures together. Recreate disposable preview databases as needed. Migrate or re-import any retained incompatible data explicitly while preserving references and provenance. After the first release, use explicit compatibility and migration rules for published contracts.

Public references preserve the meaning and scope of their original evidence independently of storage layout. Encode 64-bit counters and positions as exact decimal strings in JSON. Bind cursors to authorized query scope, knowledge, and projection boundaries and the restore generation. Server-Sent Events signal invalidation of committed resources. Clients reread those resources through authorized queries.
