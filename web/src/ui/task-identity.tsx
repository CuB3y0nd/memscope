import type { TaskAuthentication } from "../journal/schema";

/** Show the caller established at the Target's authenticated task entry. */
export function TaskIdentity({
  authentication,
}: {
  authentication: TaskAuthentication | undefined;
}) {
  const principal = authentication?.principal;
  return (
    <dl className="evidence">
      <div>
        <dt>Task identity</dt>
        <dd className="wrap-anywhere">
          {principal ? `${principal.subject} · ${principal.issuer}` : "Unknown"}
        </dd>
      </div>
      {authentication && (
        <div>
          <dt>Authentication method</dt>
          <dd className="wrap-anywhere first-letter:uppercase">
            {authentication.method.replaceAll("_", " ")}
          </dd>
        </div>
      )}
    </dl>
  );
}
