const NON_PRODUCTION_ENVIRONMENTS = new Set(["development", "test", "isolated_acceptance"]);

export function isResearchPreviewEnabled(appEnv: string | undefined, previewParam: string | null): boolean {
  const environment = appEnv || "production";
  return NON_PRODUCTION_ENVIRONMENTS.has(environment) && previewParam === "1";
}
