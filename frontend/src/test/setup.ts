import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// Routes load lazily, so the first visit to a route waits for its module.
configure({ asyncUtilTimeout: 15_000 });

afterEach(() => {
  cleanup();
});
