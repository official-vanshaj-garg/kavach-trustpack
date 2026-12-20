import { createContext, useContext, useEffect, useRef, useState, type MutableRefObject, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { readCurrent, type CheckedSource, type PackRef } from "./currentSource";
import { SourceDrawer } from "./SourceDrawer";

const ActiveSource = createContext<MutableRefObject<AbortController | null> | null>(null);

export function SourceActions({ children }: { children: ReactNode }) {
  const active = useRef<AbortController | null>(null);
  return <ActiveSource.Provider value={active}>{children}</ActiveSource.Provider>;
}

interface Props {
  target: PackRef & { docId?: string };
  children: ReactNode;
  className?: string;
  receipt?: boolean;
  onReviewed?: (ref: PackRef) => void;
}

// Re-read the exact eligible version on every open. A missing version must never
// silently redirect to a different document, even if the title is identical.
export function SourceAction({ target, children, className = "link", receipt, onReviewed }: Props) {
  const [source, setSource] = useState<CheckedSource | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const active = useContext(ActiveSource);
  useEffect(() => {
    function hide() {
      if (document.hidden) {
        pending.current?.abort();
        setWaiting(false);
        setSource(null);
      }
    }
    document.addEventListener("visibilitychange", hide);
    return () => {
      pending.current?.abort();
      document.removeEventListener("visibilitychange", hide);
    };
  }, [target.packId, target.version, target.docId]);

  async function open() {
    // Only the latest selection can open a drawer, even across different buttons.
    active?.current?.abort();
    const controller = new AbortController();
    if (active) active.current = controller;
    pending.current = controller;
    controller.signal.addEventListener("abort", () => setWaiting(false), { once: true });
    setWaiting(true);
    setUnavailable(false);
    setSource(null);
    try {
      const current = await readCurrent(target, controller.signal, receipt);
      if (!controller.signal.aborted) {
        setSource(current);
        setUnavailable(!current);
      }
    } catch {
      if (!controller.signal.aborted) setUnavailable(true);
    } finally {
      if (!controller.signal.aborted) setWaiting(false);
      if (active?.current === controller) active.current = null;
    }
  }

  return <>
    <button type="button" className={className} aria-haspopup="dialog" aria-disabled={waiting} onClick={() => { if (!waiting) void open(); }}>
      {waiting ? "Checking…" : children}
    </button>
    {unavailable && <p className="sub source-changed" role="alert">Source unavailable. Refresh or open Field Guide to check current access.</p>}
    {source && source.pack.id === target.packId && source.pack.version === target.version &&
      (!target.docId || target.docId === source.documents[0].doc_id) &&
      createPortal(<SourceDrawer pack={source.pack} evidence={source.evidence}
        packDocs={source.evidence ? null : { packId: source.pack.id, version: source.pack.version, documents: source.documents }}
        onClose={() => setSource(null)}
        onReviewed={onReviewed && (() => {
          onReviewed({ packId: source.pack.id, version: source.pack.version });
          setSource(null);
        })} />, document.body)}
  </>;
}
