import type { ReactNode } from "react";
import { Link } from "react-router";
import { BrandMark } from "@/components/brand";
import { SiteFooter } from "@/components/site-footer";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Frame of the public and attendee screens. No account is needed to use them. */
export function PublicLayout({
  children,
  className,
  width = "max-w-5xl",
}: {
  children: ReactNode;
  className?: string;
  width?: string;
}) {
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <header className="border-b border-outline-variant bg-surface">
        <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2 sm:px-6">
          <BrandMark />
          <nav aria-label="Public" className="flex flex-wrap items-center gap-1">
            <Button asChild variant="ghost" size="sm" className="h-10">
              <Link to="/explore">Explore</Link>
            </Button>
            <Button asChild variant="ghost" size="sm" className="h-10">
              <Link to="/my-tickets">My tickets</Link>
            </Button>
            <Button asChild variant="outline" size="sm" className="h-10">
              <Link to="/sign-in">Organizer sign in</Link>
            </Button>
          </nav>
        </div>
      </header>
      <main className={cn("mx-auto w-full flex-1 px-4 py-6 sm:px-6 sm:py-8", width, className)}>
        {children}
      </main>
      <SiteFooter />
    </div>
  );
}
