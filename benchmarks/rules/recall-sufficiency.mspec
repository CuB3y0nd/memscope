criterion recalled_requirement = "The actual recalled texts must collectively entail the independent required information.";

rule recall_sufficiency(required: Collection<String>) {
    on Retrieval as e;

    let recalled = map hit in e.payload.hits {
        content.text(hit.memory.content)
    };

    require semantic.satisfies(
        actual: recalled,
        evidence: required,
        criterion: recalled_requirement,
    );
}
