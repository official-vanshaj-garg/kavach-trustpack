import { useEffect, useRef, useState, type ReactNode } from "react";

interface Props {
  className: string;
  label: ReactNode;
  name?: string;
  children: ReactNode;
}

export function Popover({ className, label, name, children }: Props) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const menu = ref.current!;
    function dismiss(event: Event) {
      if (!menu.contains(event.target as Node)) menu.open = false;
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        menu.querySelector("summary")?.focus();
      }
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  return (
    <details className={`popover ${className}`} ref={ref} onToggle={e => setOpen(e.currentTarget.open)}>
      <summary aria-label={name}>{label}</summary>
      <div className="pop-panel" onClick={(e) => {
        if ((e.target as HTMLElement).closest("button")) ref.current!.open = false;
      }}>{open && children}</div>
    </details>
  );
}
