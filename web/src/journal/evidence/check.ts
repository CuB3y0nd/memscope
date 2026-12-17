import { z } from "zod";
import { eventReference, opaqueReference } from "./references";
import { journalPosition } from "./schema";

const revision = z.string().regex(/^[1-9][0-9]*$/);
const versionedRef = z.strictObject({ id: opaqueReference, revision });

/** Exact immutable approval for an independent rule. */
export const ruleReference = versionedRef;

const checkPreset = z.literal("source_fidelity");
const checkQuestion = z.discriminatedUnion("kind", [
  z.strictObject({ kind: z.literal("preset") }),
  z.strictObject({ kind: z.literal("custom"), text: z.string() }),
]);

/** Authorized starting points for a registered check. */
export const checkTemplates = z.array(
  z.strictObject({
    name: z.string(),
    preset: checkPreset,
    statement: z.string(),
    question: checkQuestion,
  }),
);

/** The persisted condition and evidence needed to reopen the editor. */
export const registeredDefinition = z.strictObject({
  statement: z.string(),
  preset: checkPreset,
  question: checkQuestion,
});

/** Frozen approved definition of a check. */
export const ruleExplanation = z.union([
  registeredDefinition,
  z.strictObject({ declaration: z.string(), criteria: z.array(z.string()) }),
]);

/** An authorized setting creates a new immutable approval. */
export type RegisteredDefinition = z.infer<typeof registeredDefinition>;
/** The origin and trigger for an operator-approved question. */
export type RegisteredApproval = {
  request_id: string;
  preset: RegisteredDefinition["preset"];
  name: string;
  question: RegisteredDefinition["question"];
  source_id: string;
  mode: CheckRule["mode"];
  replaces: CheckRule["rule"] | null;
};

/** Public rule explanation as returned by Core. */
export type RuleExplanation = z.infer<typeof ruleExplanation>;

/** Exact approved declaration available to the Workbench. */
export const checkRule = z.strictObject({
  rule: versionedRef,
  name: z.string(),
  source_id: opaqueReference,
  subject_kind: z.enum([
    "task_result",
    "retrieval",
    "state_observed",
    "context_use",
    "mutation",
  ]),
  parameter: z.string().nullable(),
  mode: z.enum(["selected", "continuous"]),
});

/** Approved revisions returned by the specifications resource. */
export const checkRules = z.array(checkRule);
/**
 *
 */
export type CheckRule = z.infer<typeof checkRule>;
/**
 *
 */
export type EventRef = z.infer<typeof eventReference>;

const source = z.discriminatedUnion("kind", [
  z.strictObject({
    kind: z.literal("Attestation"),
    note: z.string().nullable(),
  }),
  z.strictObject({
    kind: z.literal("ExistingContent"),
    owner: versionedRef,
    slot: z.number().int().nonnegative(),
  }),
  z.strictObject({ kind: z.literal("Excerpt"), origin: z.string() }),
  z.strictObject({ kind: z.literal("Benchmark"), sample_locator: z.string() }),
]);

const approvedReference = z.strictObject({
  data: versionedRef,
  texts: z.array(z.string()),
  source,
});
/**
 *
 */
export type ApprovedReference = z.infer<typeof approvedReference>;

/**
 *
 */
export const checkRegistration = z.strictObject({
  id: opaqueReference,
  input: versionedRef.nullable(),
  check_id: opaqueReference.nullable(),
  job_id: opaqueReference.nullable(),
  status: z.enum(["pending", "evaluated"]),
});
/**
 *
 */
export type CheckRegistration = z.infer<typeof checkRegistration>;

/** Current authorized reference and action capabilities for one subject. */
export const checkPreparation = z.strictObject({
  rule: checkRule,
  subject: eventReference,
  current: z
    .strictObject({ input: versionedRef, reference: approvedReference })
    .nullable(),
  reusable: z.array(approvedReference),
  can_run: z.boolean(),
  attestation_allowed: z.boolean(),
  empty_reference_allowed: z.boolean(),
  gaps: z.array(z.string()),
  registration: checkRegistration.nullable(),
});
/**
 *
 */
export type CheckPreparation = z.infer<typeof checkPreparation>;

/** Explicit reference approval payload. The declaration supplies the parameter name. */
export type ReferenceApproval =
  | { kind: "Reuse"; data: ApprovedReference["data"] }
  | {
      kind: "New";
      texts: string[];
      source:
        | { kind: "Attestation"; note: string | null }
        | { kind: "Excerpt"; origin: string; excerpt: string }
        | {
            kind: "ExistingContent";
            owner: ApprovedReference["data"];
            slot: number;
          };
    };

/** Body retained in session memory for exact submission retries. */
export type CheckSubmission = {
  rule: CheckRule["rule"];
  subject: EventRef;
  expected_input: z.infer<typeof versionedRef> | null;
  request_id: string;
  reference?: ReferenceApproval;
  confirm_applicability?: true;
  replace_existing?: true;
};

/** Immutable read result shared by all supported check subjects. */
export const checkResult = z.strictObject({
  check_id: opaqueReference,
  rule: versionedRef,
  rule_name: z.string(),
  subject: eventReference,
  through: journalPosition,
  checked_at: z.string(),
  input: versionedRef.nullable(),
  outcome: z.enum(["satisfied", "violated", "inconclusive", "not_applicable"]),
  requirements: z.array(z.boolean().nullable()),
  gaps: z.array(z.string()),
});
/**
 *
 */
export type CheckResult = z.infer<typeof checkResult>;
