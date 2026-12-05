export type AuthorizationDiagnosis = {
  state: string;
  message: string;
  checked_at: string;
  steps: Array<{
    name: string;
    state: string;
    message: string;
    http_status?: number;
    error?: string;
  }>;
};

export function JAccountDiagnostics({
  report,
}: {
  report: AuthorizationDiagnosis;
}) {
  return (
    <div aria-label="官方授权诊断">
      <p role="status">{report.message}</p>
      <details>
        <summary>查看验证步骤</summary>
        <table>
          <thead>
            <tr>
              <th>步骤</th>
              <th>结果</th>
            </tr>
          </thead>
          <tbody>
            {report.steps.map((step) => (
              <tr key={step.name}>
                <td>{step.name}</td>
                <td>
                  {step.http_status ? `HTTP ${step.http_status} · ` : ""}
                  {step.error || step.message}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
