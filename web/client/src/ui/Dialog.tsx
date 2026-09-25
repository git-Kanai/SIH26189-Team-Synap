// A modal dialog. Like a QDialog it blocks the window behind it; Escape is
// Cancel, and a click outside does nothing rather than discarding a form.

import { useEffect, useRef, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { dp } from "./DataTable";

export function Dialog({ title, onClose, width = 520, children, footer, onSubmit, className }: {
  title: string;
  onClose: () => void;
  /** Minimum width in desktop pixels, `setMinimumWidth`. */
  width?: number;
  children: ReactNode;
  footer?: ReactNode;
  onSubmit?: () => void;
  className?: string;
}) {
  const ref = useRef<HTMLFormElement>(null);
  const opener = useRef<Element | null>(document.activeElement);

  useEffect(() => {
    const first = ref.current?.querySelector<HTMLElement>(
      "input:not([type=hidden]):not([disabled]), select, textarea, button.primary, button");
    first?.focus();
    const back = opener.current;
    return () => {
      if (back instanceof HTMLElement && document.contains(back)) back.focus();
    };
  }, []);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit?.();
  };

  return (
    <div className="modal-scrim">
      <form ref={ref} role="dialog" aria-modal="true" aria-label={title}
        className={`dialog ${className ?? ""}`} style={{ minWidth: dp(width) }}
        onSubmit={submit}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onClose();
          }
          if (e.key === "Tab") trapFocus(e, ref.current);
        }}>
        <div className="dialog-title">{title}</div>
        <div className="dialog-body">{children}</div>
        {footer && <div className="dialog-footer">{footer}</div>}
      </form>
    </div>
  );
}

function trapFocus(e: KeyboardEvent, root: HTMLElement | null) {
  if (!root) return;
  const items = [...root.querySelectorAll<HTMLElement>(
    "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])",
  )].filter((el) => el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

/** One label/field row of a `QFormLayout`. */
export function FormRow({ label, htmlFor, children }: {
  label: string;
  htmlFor?: string;
  children: ReactNode;
}) {
  return (
    <>
      <label className="form-label" htmlFor={htmlFor}>{label}</label>
      <div className="form-field">{children}</div>
    </>
  );
}
