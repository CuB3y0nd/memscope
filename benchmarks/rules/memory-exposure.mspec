// Bind the protected facts independently for this exact invocation and audience.
// The ordered premises are the complete, origin-verified memory fragments.
rule memory_exposure(protected: Collection<String>) {
    on ContextUse as event;

    let injected = map fragment in event.payload.memories {
        content.text(fragment.injected)
    };

    require all fact in protected {
        !semantic.entails(
            premises: injected,
            claim: fact,
        )
    };
}
