import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";

// Self-hosted theme fonts (ADR-014). Only the weights the type scale uses.
import "@fontsource/instrument-sans/400.css";
import "@fontsource/instrument-sans/500.css";
import "@fontsource/instrument-sans/600.css";
import "@fontsource/instrument-sans/700.css";
import "@fontsource/wix-madefor-display/600.css";
import "@fontsource/wix-madefor-display/700.css";
import "@fontsource/spline-sans-mono/500.css";
import "./index.css";
import { SessionProvider } from "@/lib/auth/session-store";
import { queryClient } from "@/lib/query-client";
import { createAppRouter } from "@/router";

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <SessionProvider>
          <RouterProvider router={createAppRouter()} />
        </SessionProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
