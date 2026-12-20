import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { BookOpen, Link2, NotebookPen, Pencil, Plus, Trash2, X } from "lucide-react";
import { readCurrent, type DocumentRef, type CheckedSource } from "./currentSource";

type OpenPocket = (source?: DocumentRef) => void;
const Pocket = createContext<OpenPocket | null>(null);
export const usePocket = () => useContext(Pocket);

interface Note { id: number; text: string; source?: DocumentRef }
const limit = 24;
const empty = { id: 0, text: "" };

// Only this component sees note text. It never enters an API, URL, browser store or log.
export function PocketNotes({ children, checkSession }: {
  children: ReactNode;
  checkSession: () => Promise<boolean>;
}) {
  const [notes, setNotes] = useState<Note[]>([]);
  const [draft, setDraft] = useState<Note>(empty);
  const [deleting, setDeleting] = useState<number | null>(null);
  const [shown, setShown] = useState(false);
  const [message, setMessage] = useState("");
  const nextId = useRef(1);
  const paper = useRef<HTMLTextAreaElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const request = useRef(0);

  const close = useCallback(() => {
    ++request.current;
    dialog.current?.close();
    setShown(false);
    setDeleting(null);
    setMessage("");
    trigger.current?.focus();
  }, []);

  const open = useCallback<OpenPocket>(async source => {
    const current = ++request.current;
    const active = document.activeElement;
    trigger.current = active instanceof HTMLElement ? active : null;
    if (!await checkSession() || current !== request.current || document.hidden) return;
    if (source) {
      if (draft.source) setMessage("Your draft already has a link. Save or remove it before linking another source.");
      else {
        setDraft(prev => ({ ...prev, source }));
        setMessage("Source linked to your draft.");
      }
    }
    setShown(true);
  }, [checkSession, draft.source]);

  useEffect(() => {
    if (!shown) return;
    const element = dialog.current!;
    element.showModal();
    paper.current?.focus();
    function hide() {
      if (document.hidden) close();
    }
    document.addEventListener("visibilitychange", hide);
    return () => {
      element.close();
      document.removeEventListener("visibilitychange", hide);
    };
  }, [close, shown]);

  const full = !draft.id && notes.length >= limit;
  function save() {
    if (full || !draft.text.trim() || draft.text.length > 1000) return;
    if (draft.id) setNotes(notes.map(note => note.id === draft.id ? draft : note));
    else setNotes([{ ...draft, id: nextId.current++ }, ...notes]);
    setMessage(draft.id ? "Changes saved for this session." : "Note saved for this session.");
    setDraft(empty);
    setDeleting(null);
    paper.current?.focus();
  }

  return <Pocket.Provider value={open}>
    {children}
    {shown && <dialog className="pocket" ref={dialog} aria-labelledby="notes-title"
      onCancel={event => { event.preventDefault(); close(); }}>
      <div className="spread pocket-top">
        <h2 id="notes-title"><NotebookPen size={21} aria-hidden="true" />My Pocket Notes</h2>
        <button type="button" className="btn-icon" onClick={close} aria-label="Close notes"><X /></button>
      </div>
      <div className="pocket-body">
        <p className="sub">Personal notes only. These stay in this tab and clear on refresh, sign-out or session expiry. Keep sensitive details out.</p>
        <div className="paper">
          <label htmlFor="pocket-text">{draft.id ? "Edit your note" : "Remember something? Note it here."}</label>
          <textarea ref={paper} id="pocket-text" className="textarea" rows={4} maxLength={1000}
            autoComplete="off" autoCorrect="off" spellCheck={false} autoCapitalize="off"
            placeholder="A reminder for later…" value={draft.text}
            onChange={e => { setDraft({ ...draft, text: e.target.value }); setMessage(""); }} />
          {draft.source && <button type="button" className="link" onClick={() => {
            setDraft({ id: draft.id, text: draft.text }); setMessage("Link removed.");
          }}><Link2 size={16} />Remove source link · v{draft.source.version}</button>}
          <div className="spread">
            <small>{draft.text.length}/1000</small>
            <div className="note-actions">
              {(draft.id > 0 || draft.text || draft.source) && <button type="button" className="link"
                onClick={() => { setDraft(empty); setMessage(""); }}>Cancel</button>}
              <button type="button" className="btn btn-primary" disabled={!draft.text.trim() || draft.text.length > 1000 || full} onClick={save}>
                {!draft.id && <Plus size={16} />}{draft.id ? "Save changes" : "Save note"}</button>
            </div>
          </div>
        </div>
        <div role="status" className="sub">{full ? "Delete a note before adding another." : message}</div>
        <h3>In this session · {notes.length}</h3>
        {!notes.length && <p className="sub">Your reminders will appear here. To link a document, choose “Note this source” in a passport or receipt.</p>}
        {notes.map((note, index) => <article key={note.id} className="note" aria-label={`Note ${index + 1}`}>
          <p>{note.text}</p>
          {note.source && <LinkedDocument key={JSON.stringify(note.source)} source={note.source} />}
          <div className="note-actions">
            {deleting === note.id ? <>
              <strong>Delete this note?</strong>
              <button type="button" className="link" onClick={() => setDeleting(null)}>Keep</button>
              <button type="button" className="link danger" onClick={() => {
                setNotes(notes.filter(n => n.id !== note.id));
                if (draft.id === note.id) setDraft(empty);
                setDeleting(null); setMessage("Note deleted."); paper.current?.focus();
              }}>Delete note</button>
            </> : <>
              <button type="button" className="link" disabled={draft.id !== note.id && Boolean(draft.id || draft.text || draft.source)}
                onClick={() => { setDraft(note); setDeleting(null); setMessage(""); paper.current?.focus(); }}>
                <Pencil size={15} />Edit</button>
              <button type="button" className="link" onClick={() => setDeleting(note.id)}><Trash2 size={15} />Delete</button>
            </>}
          </div>
        </article>)}
      </div>
    </dialog>}
  </Pocket.Provider>;
}

function LinkedDocument({ source }: { source: DocumentRef }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<CheckedSource | null>();
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const { signal } = controller;
    readCurrent(source, signal).then(result => {
      if (!signal.aborted) setData(result);
    }).catch(() => { if (!signal.aborted) setData(null); });
    return () => controller.abort();
  }, [open, source]);
  const doc = data?.documents[0];
  return <div>
    <button className="link" type="button" aria-expanded={open} onClick={() => {
      setData(undefined); setOpen(!open);
    }}><BookOpen size={16} />{open ? "Close source" : "Check linked source"} · v{source.version}</button>
    {open && <div className="note-source" role="status">
      {doc ? <>
        <div className="eyebrow">Signed source · v{source.version}</div>
        <h3>{doc.title}</h3>
        <blockquote>{doc.text}</blockquote>
        <small>{doc.source_name} · {doc.source_section}</small>
      </> : data === null ? "This version is unavailable. Open Field Guide for current sources." : "Checking access and version…"}
    </div>}
  </div>;
}
