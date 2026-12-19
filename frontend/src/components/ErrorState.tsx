import { AlertCircle } from "lucide-react";

interface ErrorStateProps {
  code?: string;
  message: string;
  requestId?: string | null;
}

export function ErrorState({ code, message, requestId }: ErrorStateProps) {
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
      <div>
        <div>
          {code ? <strong>{code}: </strong> : null}
          <span>{message}</span>
        </div>
        {requestId && (
          <div style={{ fontSize: 12, marginTop: 4, opacity: 0.85 }}>
            Request ID: <code>{requestId}</code>
          </div>
        )}
      </div>
    </div>
  );
}
