import { Link } from "react-router";

import { AuthLayout } from "@/components/auth-layout";
import { Button } from "@/components/ui/button";

export function NotFoundRoute() {
  return (
    <AuthLayout title="Page not found" description="The page you requested does not exist.">
      <Button asChild size="lg" className="w-full">
        <Link to="/">Back to home</Link>
      </Button>
    </AuthLayout>
  );
}
