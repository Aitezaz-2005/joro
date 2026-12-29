import { ArrowRight, CalendarDays, QrCode, Ticket, type LucideIcon } from "lucide-react";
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

// Version 1 only: free events, QR tickets and check-in. Paused features are not mentioned.
const STEPS: readonly Step[] = [
  {
    number: "01",
    title: "Create your event",
    body: "Register your organization, get approved, then publish an event with a date, a place, and a number of seats.",
    icon: CalendarDays,
  },
  {
    number: "02",
    title: "Attendees get a QR ticket",
    body: "People register with a name and email. No password is needed. The ticket is a QR code on their phone.",
    icon: Ticket,
  },
  {
    number: "03",
    title: "Check people in at the door",
    body: "Scan tickets with a phone. Each ticket works once. Invite your team as Manager or Check-in Staff.",
    icon: QrCode,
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
      <Button asChild size="lg" variant="ghost" className="w-full sm:w-auto">
        <Link to="/explore">Explore events</Link>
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
            Joro helps organizations and communities run events. Create an event, share the link,
            and check people in with QR codes.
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
                Three steps from idea to full house.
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
            Run your next event with less effort.
          </h2>
          <p className="max-w-xl text-body-lg text-on-surface-variant">
            Looking for something to attend? Browse upcoming events and get your ticket in a minute.
          </p>
          <PrimaryActions />
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}
