// Mirror of backend/app/contracts.py. Keep both in sync.
export interface Procedure {
  id: string;
  title: string;
}

export interface ExtractionResult {
  document_id: string;
  filename: string;
  document_type: string;
  confidence: number;
  fields: Record<string, { value: string; confidence: number; box: number[] | null; needs_verification?: boolean }>;
  warnings: string[];
  ocr_text?: string;
}

export interface Issue {
  code: string;
  severity: "error" | "warning";
  message: string;
  document_type: string | null;
  field: string | null;
}

export interface Report {
  status: "INCOMPLETE" | "READY_FOR_REVIEW" | "APPROVED";
  checklist: { document_type: string; label: string; provided: boolean }[];
  issues: Issue[];
  form: Record<string, string>;
  approved_by: string | null;
}

export interface ChatResponse {
  answer: string;
  citations: { source: string; section: string; excerpt: string }[];
}
