# Domain guidance

Consult the [glossary](../../GLOSSARY.md) and the relevant [architecture decisions](../adr/) before changing shared terms or boundaries. Use glossary terms in public contracts, issues, and tests.

Keep the Target's native state, Journal observations, and independent check inputs and historical read permissions distinct. Establish recall, context use, business outcomes, and causal effects from their own evidence. Keep unavailable evidence and unconfirmed causes visible.

Use Source for the registered evidence origin and Producer for the process sending it. A missing expected observation remains a coverage gap. A revision can change what can be verified without changing an earlier observation.

Record a durable scope or authority decision in an ADR, with the evidence and trade-off. Update the glossary when a domain term changes. [Architecture](../architecture.md) · [Registered checks](../checks.md)
