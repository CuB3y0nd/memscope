criterion current_state = "Preserve current facts and distinguish historical facts and future intentions from current or completed events as required by the independent reference.";

rule effective_state(reference: Collection<String>) {
    on StateObserved as e;

    let texts = map memory in obs.memories(e.payload.snapshot) {
        content.text(memory.content)
    };

    require semantic.satisfies(
        actual: texts,
        evidence: reference,
        criterion: current_state,
    );
}
