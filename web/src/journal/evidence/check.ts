import { z } from "zod";
import {
  investigationEvidenceKind,
  investigationSettings,
  type InvestigationSettings,
} from "./investigation.ts";
import { eventReference, opaqueReference } from "./references.ts";
import { journalPosition } from "./schema.ts";

const revision = z.string().regex(/^[1-9][0-9]*$/);
const versionedRef = z.strictObject({ id: opaqueReference, revision });

/** Exact immutable approval for an independent check. */
export const checkReference = versionedRef;

const checkPreset = z.enum([
  "source_fidelity",
  "task_completion",
  "task_behavior",
  "effective_state",
  "state_transition",
  "recall_coverage",
  "context_coverage",
]);
const subjectKind = z.enum([
  "task_result",
  "retrieval",
  "state_observed",
  "context_use",
  "mutation",
]);
const sourceKind = z.enum(["backend", "execution"]);

/** Sources the operator may bind to a supported check. */
export const checkSources = z.array(
  z.strictObject({ id: opaqueReference, kind: sourceKind }),
);

const checkQuestion = z.discriminatedUnion("kind", [
  z.strictObject({ kind: z.literal("preset") }),
  z.strictObject({ kind: z.literal("custom"), text: z.string() }),
]);

/** Authorized starting points for a registered check. */
export const checkTemplates = z.array(
  z.strictObject({
    name: z.string(),
    source_kind: sourceKind,
    subject_kind: subjectKind,
    continuous: z.boolean(),
    custom_question: z.boolean(),
    requires_reference: z.boolean(),
    preset: checkPreset,
    statement: z.string(),
    question: checkQuestion,
    investigation_evidence: z.array(investigationEvidenceKind).max(3),
    investigation: investigationSettings,
  }),
);

/** A supported starting point and the settings the operator can change. */
export type CheckTemplate = z.infer<typeof checkTemplates>[number];

/** The persisted condition and evidence needed to reopen the editor. */
export const registeredDefinition = z.strictObject({
  statement: z.string(),
  preset: checkPreset,
  question: checkQuestion,
  investigation: investigationSettings.nullable(),
  attestation_allowed: z.boolean(),
  empty_reference_allowed: z.boolean(),
  fact_supply_verified: z.boolean(),
});

/** Frozen approved definition of a check. */
export type RegisteredDefinition = z.infer<typeof registeredDefinition>;
/** The origin and trigger for an operator-approved question. */
export type RegisteredApproval = {
  request_id: string;
  preset: RegisteredDefinition["preset"];
  name: string;
  question: RegisteredDefinition["question"];
  source_id: string;
  mode: CheckApproval["mode"];
  investigation: InvestigationSettings;
  attestation_allowed?: boolean;
  empty_reference_allowed?: boolean;
  fact_supply_verified?: boolean;
  replaces: CheckApproval["check"] | null;
};

/** A specific approved revision, including the observation kind it accepts. */
export const checkApproval = z.strictObject({
  check: versionedRef,
  name: z.string(),
  source_id: opaqueReference,
  subject_kind: subjectKind,
  requires_reference: z.boolean(),
  mode: z.enum(["selected", "continuous"]),
});

/** Active revisions visible to the current operator. */
export const checkApprovals = z.array(checkApproval);
/** Selected or continuously monitored check. */
export type CheckApproval = z.infer<typeof checkApproval>;
/** A recorded observation in its registered source. */
export type EventRef = z.infer<typeof eventReference>;

/** Latest unsettled public checks, with pending work ahead of inconclusive results. */
export const pendingChecks = z.strictObject({
  items: z
    .array(
      z.strictObject({
        check: checkReference,
        subject: eventReference,
        through: journalPosition,
        age_seconds: z.string().regex(/^(0|[1-9][0-9]*)$/),
        check_id: opaqueReference.nullable(),
        job_id: opaqueReference.nullable().optional(),
      }),
    )
    .max(50),
  truncated: z.boolean(),
});

/** The exact revision and observation to reopen for review. */
export type PendingCheck = z.infer<typeof pendingChecks>["items"][number];

/** Authorized evidence for one observation, before registration or dispatch. */
export const checkPreview = z.strictObject({
  subject: eventReference,
  through: journalPosition,
  review_bytes: z.int().nonnegative(),
  requests: z.int().nonnegative(),
  evidence: z.array(
    z.strictObject({
      event: eventReference,
      role: z.string(),
      slot: z.int().nonnegative(),
      bytes: z.int().nonnegative(),
      text: z.string().nullable(),
      truncated: z.boolean(),
    }),
  ),
  gaps: z.array(z.string()),
});

/** Original occurrences, visible excerpts and remaining blockers. */
export type CheckPreview = z.infer<typeof checkPreview>;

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
/** A versioned independent input with its provenance. */
export type ApprovedReference = z.infer<typeof approvedReference>;

/** The durable registration returned by an explicit submission. */
export const checkRegistration = z.strictObject({
  id: opaqueReference,
  input: versionedRef.nullable(),
  check_id: opaqueReference.nullable(),
  job_id: z.uuid().nullable(),
  status: z.enum(["pending", "evaluated"]),
});
/** A registered selection, with its review or result reference. */
export type CheckRegistration = z.infer<typeof checkRegistration>;

/** Current authorized reference and action capabilities for one subject. */
export const checkPreparation = z.strictObject({
  check: checkApproval,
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
  review: z
    .strictObject({
      request_sha256: z.string().regex(/^[a-f0-9]{64}$/),
      support: z.enum(["source", "stored_memory"]),
    })
    .nullable(),
  preview: checkPreview,
});
/** A selected observation and the admissible ways to check it. */
export type CheckPreparation = z.infer<typeof checkPreparation>;

/** Reuse an independent input or approve new material with its origin. */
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
  check: CheckApproval["check"];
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
  check: versionedRef,
  check_name: z.string(),
  method: z.enum(["local", "independent_review"]),
  method_version: z.literal(1),
  subject: eventReference,
  through: journalPosition,
  checked_at: z.string(),
  input: versionedRef.nullable(),
  outcome: z.enum(["satisfied", "violated", "inconclusive", "not_applicable"]),
  requirements: z.array(z.boolean().nullable()),
  state_scope_invalid: z.literal(true).optional(),
  gaps: z.array(z.string()),
  uncertainty: z
    .strictObject({
      headline: z.string().min(1).max(96),
      explanation: z.string().min(1).max(512),
      stored_excerpt: z.string().min(1).max(512),
      source_excerpts: z.array(z.string().min(1).max(512)).min(1).max(4),
    })
    .optional(),
});
/** Immutable result for one approval, recording and knowledge boundary. */
export type CheckResult = z.infer<typeof checkResult>;
