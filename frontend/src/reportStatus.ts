import type { Report } from "./types";

export function modificationLockMessage(report: Report): string | null {
  if (report.approved_by || report.status === "APPROVED") {
    return "Dossier validé : modification impossible";
  }
  if (report.blocked_reason) {
    return `Dossier bloqué par le validateur : ${report.blocked_reason}`;
  }
  return null;
}

export function blockedDataMessage(report: Report): string | null {
  if (report.status !== "BLOCKED" || report.blocked_reason || report.approved_by) return null;
  if (report.issues.some(
    (issue) => issue.code === "INCONSISTENT_FIELD" && issue.severity === "error",
  )) {
    return "Dossier bloqué : données incohérentes";
  }
  if (report.issues.some(
    (issue) => issue.code === "EXPIRED_DOCUMENT" && issue.severity === "error",
  )) {
    return "Dossier bloqué : document expiré";
  }
  return "Dossier bloqué : anomalies détectées";
}
