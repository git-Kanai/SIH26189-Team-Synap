import { GLYPHS } from "./generated/icons";

/**
 * One of the desktop's 72 hand-authored glyphs, inline. Drawn in
 * `currentColor`, so it follows the text colour of whatever holds it, which
 * is how hover and checked states recolour it without a second asset.
 */
export function Icon({ name, size = 16 }: { name: string; size?: number }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 20 20"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      // The bodies are this project's own generated SVG, not user input.
      dangerouslySetInnerHTML={{ __html: GLYPHS[name] ?? "" }}
    />
  );
}
