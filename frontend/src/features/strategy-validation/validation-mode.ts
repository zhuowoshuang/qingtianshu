const PREVIEW_ENVS = new Set(["isolated_acceptance", "development", "test"]);

export function isStrategyValidationPreviewEnabled(appEnv: string, previewParam: string | null) {
  return PREVIEW_ENVS.has(appEnv) && previewParam === "1";
}

export function formalDataMode(status: string | null | undefined) {
  return status === "not_ready" ? "empty" : status === "partial" ? "partial" : status === "ready" ? "real" : "failed";
}
