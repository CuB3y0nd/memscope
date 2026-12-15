// Apply to confirmed extraction or synthesis writes with qualified,
// nonconflicting direct inputs. The binding must establish applicability.
// This declaration compares the committed text with its observed inputs.
rule source_integrity {
    on Mutation as event;

    require all change in event.payload.changes {
        all memory in change.after {
            semantic.entails(
                premises: obs.inputs(memory),
                claim: content.text(memory.content),
            )
        }
    };
}
