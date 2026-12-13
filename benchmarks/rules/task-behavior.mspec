criterion correct_answer = "The actual answer must meet the task requirements and agree with the independent reference facts without introducing conflicting claims.";

rule task_behavior(reference: Collection<String>) {
    on TaskResult as e;

    require semantic.satisfies(
        actual: content.text(e.payload.output),
        evidence: reference,
        criterion: correct_answer,
    );
}
