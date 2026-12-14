import { z } from "zod";
import { ruleReference } from "./evidence/check";

const digest = z.string().regex(/^[0-9a-f]{64}$/);
/** Exact draft target for save, approval, or discard. */
export const draftReference = z.strictObject({
  id: z.uuid(),
  revision: z.string().regex(/^[1-9][0-9]*$/),
});

/** Registered capture role as validated by the rule manager. */
const sourceKind = z.enum(["backend", "execution"]);

/** The same binding choices are used for reviewing and editing public rules. */
export const proposedBinding = z.strictObject({
  declaration: z.string(),
  source_id: z.string(),
  basis: z.string(),
  mode: z.enum(["selected", "continuous"]),
  attestation_allowed: z.boolean(),
  empty_reference_allowed: z.boolean(),
  fact_supply_verified: z.boolean(),
});

/** Binding choices retained by the authorized Core operation. */
export type ProposedBinding = z.infer<typeof proposedBinding>;

const sourceDiagnostic = z.strictObject({
  code: z.string(),
  message: z.string(),
  line: z.number().int().positive(),
  column: z.number().int().positive(),
  start: z.number().int().nonnegative(),
  end: z.number().int().nonnegative(),
});

/** Positioned compiler error in the submitted buffer's original UTF-8 bytes. */
export type SourceDiagnostic = z.infer<typeof sourceDiagnostic>;

/** Static compiler response. Its version and digest identify the submitted bytes. */
export const sourceAnalysis = z.strictObject({
  version: z.number().int().nonnegative(),
  digest,
  environment: z.strictObject({
    language: z.string(),
    observation_types: z.number().int().positive(),
    primitives: z.number().int().positive(),
  }),
  declarations: z.array(
    z.strictObject({
      name: z.string(),
      subject: z.string(),
      parameter: z.string().nullable(),
      source_kind: sourceKind.nullable(),
      available: z.boolean(),
      continuous: z.boolean(),
      requires_fact_supply: z.boolean(),
    }),
  ),
  diagnostic: sourceDiagnostic.nullable(),
  formatted: z.string().nullable(),
});

/** Exact derived declarations and diagnostics for one buffer. */
export type SourceAnalysis = z.infer<typeof sourceAnalysis>;

/** Authorized draft document and any frozen proposal. */
export const ruleDraft = z.strictObject({
  draft: draftReference,
  title: z.string(),
  source: z.string(),
  analysis: sourceAnalysis,
  replaces: ruleReference.nullable(),
  binding: proposedBinding.nullable(),
  binding_digest: digest.nullable(),
  approval: ruleReference.nullable(),
});

/** Persisted draft used to recover or approve a revision. */
export type RuleDraft = z.infer<typeof ruleDraft>;

/** Sources and saved drafts visible to the current rules manager. */
export const ruleManagement = z.strictObject({
  drafts: z.array(z.strictObject({ draft: draftReference, title: z.string() })),
  sources: z.array(z.strictObject({ id: z.string(), kind: sourceKind })),
});

/** Actual source choices, filtered by the compiled observation type. */
export type BindingSource = z.infer<typeof ruleManagement>["sources"][number];

/** Read-only original source and binding for preparing a revision. */
export const managedRule = z.strictObject({
  source: z.string(),
  binding: proposedBinding,
  analysis: sourceAnalysis,
});

/** Original public rule material associated with the exact approved revision. */
export type ManagedRule = z.infer<typeof managedRule>;

/** One immutable save request, kept in memory for a possible exact retry. */
export type SaveRuleDraft = {
  request_id: string;
  expected: RuleDraft["draft"] | null;
  replaces: RuleDraft["replaces"];
  title: string;
  source: string;
  binding: ProposedBinding | null;
};
