import { Link } from "react-router";

import { Button } from "@/components/ui/button";

export function NotFoundRoute() {
  return (
    <main className="mx-auto max-w-2xl p-8">
      <h1 className="text-3xl font-semibold">Page not found</h1>
      <p className="mt-4 text-neutral-600">The page you requested does not exist.</p>
      <Button asChild className="mt-6">
        <Link to="/">Back to home</Link>
      </Button>
    </main>
  );
}
