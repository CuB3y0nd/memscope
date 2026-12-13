// Approve only when the actual retrieval is required to supply these facts.
rule recall_coverage(reference: Collection<String>) {
    on Retrieval as e;

    let recalled = map hit in e.payload.hits {
        content.text(hit.memory.content)
    };

    require all fact in reference {
        semantic.entails(
            premises: recalled,
            claim: fact,
        )
    };
}
