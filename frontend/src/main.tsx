import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";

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
