import { ArrowRight, Building2, ClipboardCheck, LayoutGrid, type LucideIcon } from "lucide-react";
import { Link } from "react-router";

import { BrandMark } from "@/components/brand";
import { SiteFooter } from "@/components/site-footer";
import { Button } from "@/components/ui/button";

interface Step {
  number: string;
  title: string;
  body: string;
  icon: LucideIcon;
}

// Only what exists today (spec 05b, Requirement 5.1). Signed-in visitors reach their workspace
// through "Sign in", which forwards them because the sign-in route redirects signed-in users.
const STEPS: readonly Step[] = [
  {
    number: "01",
    title: "Apply for a workspace",
    body: "Create an account and describe your organization: its name, address slug, category, and currency.",
    icon: Building2,
  },
  {
    number: "02",
    title: "Get reviewed",
    body: "A Platform Administrator approves the application. You can follow its status, and the reason if it is declined.",
    icon: ClipboardCheck,
  },
  {
    number: "03",
    title: "Run it in one place",
    body: "Keep your organization's details current and switch between every organization you belong to.",
    icon: LayoutGrid,
  },
];

function PrimaryActions() {
  return (
    <div className="flex w-full flex-col justify-center gap-3 sm:w-auto sm:flex-row">
      <Button asChild size="lg" className="w-full sm:w-auto">
        <Link to="/sign-up">
          Get started
          <ArrowRight aria-hidden="true" />
        </Link>
      </Button>
      <Button asChild size="lg" variant="outline" className="w-full sm:w-auto">
        <Link to="/sign-in">Sign in</Link>
      </Button>
    </div>
  );
}

export function HomeRoute() {
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <header className="bg-grid">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <BrandMark />
          <nav aria-label="Account" className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm" className="h-10">
              <Link to="/sign-in">Sign in</Link>
            </Button>
            <Button asChild size="sm" className="h-10">
              <Link to="/sign-up">Get started</Link>
            </Button>
          </nav>
        </div>

        <section
          aria-labelledby="hero-heading"
          className="mx-auto grid w-full max-w-3xl justify-items-center gap-6 px-4 pt-8 pb-16 text-center sm:pt-16"
        >
          <h1
            id="hero-heading"
            className="text-display-lg-mobile text-on-surface sm:text-display-lg"
          >
            Your community operations, <br className="hidden sm:inline" />
            <span className="rounded-md bg-surface px-2 text-primary shadow-card [box-decoration-break:clone]">
              calm and organized.
            </span>
          </h1>
          <p className="max-w-xl text-body-lg text-on-surface-variant">
            Joro gives each organization its own secure workspace. Apply, get approved, and manage
            your organizations from one calm place.
          </p>
          <PrimaryActions />
        </section>
      </header>

      <main className="flex-1">
        <section
          aria-labelledby="steps-heading"
          className="border-y border-outline-variant bg-surface-container-low"
        >
          <div className="mx-auto grid w-full max-w-5xl gap-8 px-4 py-12 sm:px-6">
            <div className="grid gap-2 text-center">
              <p className="text-label-md tracking-wide text-primary uppercase">How it works</p>
              <h2 id="steps-heading" className="text-headline-lg">
                Three steps to an organized workspace.
              </h2>
            </div>
            <ol className="grid gap-4 md:grid-cols-3">
              {STEPS.map((step) => (
                <li
                  key={step.number}
                  className="grid content-start gap-3 rounded-lg border border-outline-variant bg-surface p-6 shadow-card"
                >
                  <div className="flex items-center justify-between">
                    <span className="rounded-sm bg-primary-container px-2 py-0.5 font-mono text-mono-md text-on-primary-container">
                      {step.number}
                    </span>
                    <step.icon aria-hidden="true" className="size-5 text-on-surface-variant" />
                  </div>
                  <h3 className="text-title-lg">{step.title}</h3>
                  <p className="text-body-md text-on-surface-variant">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section
          aria-labelledby="cta-heading"
          className="mx-auto grid w-full max-w-3xl justify-items-center gap-4 px-4 py-12 text-center"
        >
          <h2 id="cta-heading" className="text-headline-lg">
            Make organization operations a little easier.
          </h2>
          <p className="max-w-xl text-body-lg text-on-surface-variant">
            Every organization keeps its data in its own workspace, and the server checks every
            request.
          </p>
          <PrimaryActions />
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}
