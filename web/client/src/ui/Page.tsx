// The furniture every analysis tab is built from, `_new_scroll_tab`,
// `_about_strip`, `_section_label`, `_note`.

import { useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Icon } from "../Icon";

/**
 * An analysis tab: the page scrolls as one, and the method behind it sits in
 * a collapsed strip rather than between the analyst and the data.
 */
export function ScrollPage({ about, children, className }: {
  about?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`scroll-page ${className ?? ""}`}>
      <div className="scroll-page-body">
        {about && <AboutStrip text={about} />}
        {children}
      </div>
    </div>
  );
}

export function AboutStrip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="about-strip">
      <button type="button" className="about-toggle" aria-expanded={open}
        onClick={() => setOpen((o) => !o)}>
        <span className={`arrow ${open ? "down" : ""}`} aria-hidden="true" />
        About this analysis
      </button>
      {open && <p className="note">{text}</p>}
    </div>
  );
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <h3 className="section-label">{children}</h3>;
}

export function SectionHeader({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="section-header">
      <h2>{title}</h2>
      {sub && <p className="sub-header">{sub}</p>}
    </div>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="note">{children}</p>;
}

export function Callout({ children }: { children: ReactNode }) {
  return <div className="callout">{children}</div>;
}

export function ButtonRow({ children }: { children: ReactNode }) {
  return <div className="button-row">{children}</div>;
}

export function Button({ primary, icon, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  primary?: boolean;
  icon?: string;
}) {
  return (
    <button type="button" {...rest} className={`push ${primary ? "primary" : ""} ${rest.className ?? ""}`}>
      {icon && <Icon name={icon} size={11} />}
      {children}
    </button>
  );
}

export function Loading({ what }: { what: string }) {
  return <p className="hint">Loading {what}…</p>;
}

export function ErrorLine({ error }: { error: unknown }) {
  return <p className="error-line">{error instanceof Error ? error.message : String(error)}</p>;
}
