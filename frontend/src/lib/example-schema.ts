import { z } from "zod";

/** Example schema used by tests only. It demonstrates field-level validation. */
export const exampleSchema = z.object({
  name: z.string().trim().min(1, "Name is required").max(100),
  message: z.string().trim().min(1, "Message is required").max(500),
});

export type ExampleInput = z.infer<typeof exampleSchema>;
