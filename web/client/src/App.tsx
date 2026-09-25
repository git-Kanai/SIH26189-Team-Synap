// The window: brand bar, ribbon, workspace, status bar, faithful to the
// desktop shell by decision (WEB_PORT_PLAN §3a). CSS Grid at 100dvh with no
// document scroll: every panel scrolls inside itself.

import { useEffect, useState } from "react";
import { installShortcuts } from "./commands";
import { Dialogs } from "./dialogs/Dialogs";
import { BrandBar } from "./shell/BrandBar";
import { Palette } from "./shell/Palette";
import { Ribbon } from "./shell/Ribbon";
import { StatusBar } from "./shell/StatusBar";
import { Workspace } from "./shell/Workspace";
import * as a from "./state/actions";
import { installRoute } from "./state/route";
import { getState } from "./state/store";

export function App() {
  useEffect(() => installShortcuts(), []);
  useEffect(() => installRoute(), []);
  useEffect(() => {
    document.documentElement.dataset.theme = getState().theme;
  }, []);
  const dropping = useCsvDrop();

  return (
    <div className="app">
      <BrandBar />
      <Ribbon />
      <Workspace />
      <StatusBar />
      <Palette />
      <Dialogs />
      {dropping && (
        <div className="drop-hint" aria-live="polite">
          Drop a CSV to import it as a data source
        </div>
      )}
    </div>
  );
}

/**
 * Drag a CSV onto the window to import it, the browser's file APIs make
 * this nicer than any file dialog. It opens the same review-before-it-lands
 * dialog as File > Import Data Source.
 */
function useCsvDrop(): boolean {
  const [dropping, setDropping] = useState(false);
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => !!e.dataTransfer && [...e.dataTransfer.types].includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth += 1;
      setDropping(true);
    };
    const leave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (!depth) setDropping(false);
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setDropping(false);
      const file = e.dataTransfer?.files[0];
      if (!file) return;
      if (!/\.csv$/i.test(file.name)) {
        a.messageBox("Import Data Source",
          `${file.name} is not a CSV file. Drop a call-record or transaction CSV to import it.`);
        return;
      }
      a.openDialog({ kind: "import", file });
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, []);
  return dropping;
}
