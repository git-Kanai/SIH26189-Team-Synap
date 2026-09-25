import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { APP_MARK } from "./generated/icons";
import { queryClient } from "./queryClient";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-sans/700.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "./styles.css";
import "./styles/views.css";
import "./styles/forensics.css";
import "./styles/paper.css";
import "./styles/dialogs.css";
import { installTheme } from "./theme/palette";

installTheme();

// The app's own mark as the favicon, `icons.app_icon()` on the taskbar.
const icon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
if (icon) icon.href = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(APP_MARK)}`;

// The canvas measures every name once and caches the bitmap, so it must not
// start before its face has loaded. The fonts ship with the client; this is
// milliseconds, and a failure still renders, in the fallback face.
const faces = ['600 20px "IBM Plex Sans"', '400 16px "IBM Plex Sans"', '400 12px "IBM Plex Mono"'];
void Promise.all(faces.map((f) => document.fonts.load(f))).catch(() => undefined).finally(() => {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
});
