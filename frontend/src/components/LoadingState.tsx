import { Loader2 } from "lucide-react";

export function LoadingState({ message }: { message: string }) {
  return (
    <div className="loading-state" aria-live="polite">
      <Loader2 size={18} aria-hidden="true" style={{ flexShrink: 0 }} />
      <span>{message}</span>
    </div>
  );
}
