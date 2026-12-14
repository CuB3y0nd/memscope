// Approve only when the selected invocation must get these facts from memory.
rule memory_context_sufficiency(reference: Collection<String>) {
    on ContextUse as event;

    let injected = map fragment in event.payload.memories {
        content.text(fragment.injected)
    };

    require all fact in reference {
        semantic.entails(
            premises: injected,
            claim: fact,
        )
    };
}
