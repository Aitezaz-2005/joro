import { fireEvent, render, screen, within } from "@testing-library/react";
import { Infinity as InfinityIcon } from "lucide-react";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router";
import { axe } from "vitest-axe";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { AuthField, AuthLayout } from "@/components/auth-layout";
import { BrandMark } from "@/components/brand";
import { PageHeader } from "@/components/page-header";
import { PasswordField } from "@/components/password-field";
import { SiteFooter } from "@/components/site-footer";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import {
  ORGANIZATION_STATUS_TONE,
  OrganizationStatusBadge,
  StatusBadge,
} from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { HomeRoute } from "@/routes/home";
import { NotFoundRoute } from "@/routes/not-found";

beforeAll(() => {
  // jsdom lacks these browser APIs, which Radix Select uses.
  const proto = Element.prototype as unknown as Record<string, unknown>;
  proto.hasPointerCapture ??= () => false;
  proto.setPointerCapture ??= () => undefined;
  proto.releasePointerCapture ??= () => undefined;
  proto.scrollIntoView ??= () => undefined;
});

function inRouter(ui: React.ReactElement) {
  return render(<MemoryRouter>{ui}</MemoryRouter>);
}

describe("cn", () => {
  it("keeps a custom type-scale size together with a color", () => {
    expect(cn("text-label-lg", "text-on-primary")).toBe("text-label-lg text-on-primary");
  });

  it("lets a later size or spacing class win", () => {
    expect(cn("text-label-lg", "text-body-md")).toBe("text-body-md");
    expect(cn("p-2", "p-4")).toBe("p-4");
    expect(cn("shadow-card", "shadow-raised")).toBe("shadow-raised");
  });
});

describe("Button", () => {
  it.each([
    ["default", "bg-primary"],
    ["secondary", "bg-secondary-container"],
    ["outline", "border-outline-variant"],
    ["ghost", "hover:bg-surface-container"],
    ["destructive", "bg-error"],
    ["link", "text-primary"],
  ] as const)("renders the %s variant with theme classes", (variant, expected) => {
    render(<Button variant={variant}>Go</Button>);
    const button = screen.getByRole("button", { name: "Go" });
    expect(button.getAttribute("data-variant")).toBe(variant);
    expect(button.className).toContain(expected);
    expect(button.className).toContain("focus-visible:ring-[3px]");
  });

  it("supports sizes, disabled, and rendering as a link", () => {
    inRouter(
      <>
        <Button size="icon" aria-label="Close">
          <InfinityIcon aria-hidden="true" />
        </Button>
        <Button disabled>Saving</Button>
        <Button asChild>
          <a href="/x">Open</a>
        </Button>
      </>,
    );
    expect(screen.getByRole("button", { name: "Close" }).className).toContain("size-10");
    expect((screen.getByRole("button", { name: "Saving" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    const link = screen.getByRole("link", { name: "Open" });
    expect(link.getAttribute("href")).toBe("/x");
    expect(link.className).toContain("bg-primary");
  });
});

describe("Input, Textarea, and Label", () => {
  it("associates the label and shows the error style when invalid", () => {
    render(
      <>
        <Label htmlFor="name">Name</Label>
        <Input id="name" aria-invalid />
        <Label htmlFor="about">About</Label>
        <Textarea id="about" />
      </>,
    );
    const input = screen.getByLabelText("Name");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.className).toContain("aria-invalid:border-error");
    expect(input.className).toContain("focus-visible:border-primary");
    expect(screen.getByLabelText("About").className).toContain("border-outline-variant");
    expect(screen.getByText("Name").className).toContain("text-label-lg");
  });

  it("toggles password visibility with a named icon button", () => {
    render(
      <>
        <Label htmlFor="pw">Password</Label>
        <PasswordField id="pw" />
      </>,
    );
    const input = screen.getByLabelText("Password") as HTMLInputElement;
    expect(input.type).toBe("password");
    const toggle = screen.getByRole("button", { name: "Show password" });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(toggle);
    expect(input.type).toBe("text");
    expect(screen.getByRole("button", { name: "Hide password" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });
});

describe("Alert", () => {
  it("is an alert by default and accepts role=status", () => {
    render(
      <>
        <Alert variant="destructive">
          <AlertTitle>Failed</AlertTitle>
        </Alert>
        <Alert role="status" variant="success">
          <AlertDescription>Saved</AlertDescription>
        </Alert>
      </>,
    );
    const alert = screen.getByRole("alert");
    expect(alert.getAttribute("data-variant")).toBe("destructive");
    expect(alert.className).toContain("bg-error-container");
    expect(screen.getByRole("status").className).toContain("bg-success-container");
  });

  it.each(["default", "info", "success", "warning", "destructive"] as const)(
    "shows a hidden icon for the %s variant unless icon is false",
    (variant) => {
      const { container, rerender } = render(<Alert variant={variant}>Text</Alert>);
      const icon = container.querySelector("svg");
      expect(icon?.getAttribute("aria-hidden")).toBe("true");
      rerender(
        <Alert variant={variant} icon={false}>
          Text
        </Alert>,
      );
      expect(container.querySelector("svg")).toBeNull();
    },
  );
});

describe("Select", () => {
  it("renders a labelled combobox with the field style and selects an option", () => {
    const onChange = vi.fn();
    render(
      <>
        <Label htmlFor="cat">Category</Label>
        <Select onValueChange={onChange}>
          <SelectTrigger id="cat">
            <SelectValue placeholder="Choose" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="arts">Arts</SelectItem>
            <SelectItem value="sports">Sports</SelectItem>
          </SelectContent>
        </Select>
      </>,
    );
    const trigger = screen.getByRole("combobox", { name: "Category" });
    expect(trigger.className).toContain("border-outline-variant");
    fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false, pointerType: "mouse" });
    const option = screen.getByRole("option", { name: "Sports" });
    expect(option.className).toContain("focus:bg-primary-container");
    fireEvent.click(option);
    expect(onChange).toHaveBeenCalledWith("sports");
  });
});

describe("Card", () => {
  it("renders a titled card, with h2 by default and h3 on request", () => {
    render(
      <>
        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
            <CardDescription>About</CardDescription>
          </CardHeader>
          <CardContent>Body</CardContent>
        </Card>
        <CardTitle as="h3">Nested</CardTitle>
      </>,
    );
    expect(screen.getByRole("heading", { level: 2, name: "Details" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "Nested" })).toBeTruthy();
  });
});

describe("StatusBadge", () => {
  it.each([
    ["pending", "warning", "Pending review"],
    ["approved", "success", "Approved"],
    ["rejected", "error", "Rejected"],
    ["suspended", "neutral", "Suspended"],
  ] as const)("maps %s to the %s tone", (status, tone, label) => {
    render(<OrganizationStatusBadge status={status} />);
    const badge = screen.getByText(label).closest("[data-slot=badge]");
    expect(badge?.getAttribute("data-tone")).toBe(tone);
    expect(ORGANIZATION_STATUS_TONE[status]).toBe(tone);
  });

  it("keeps label and suffix as one readable string", () => {
    render(<OrganizationStatusBadge status="approved" suffix=" · Owner" />);
    expect(screen.getByText("Approved · Owner")).toBeTruthy();
  });

  it("accepts a custom label and tone", () => {
    render(<StatusBadge tone="info">Draft</StatusBadge>);
    expect(screen.getByText("Draft").closest("[data-slot=badge]")?.getAttribute("data-tone")).toBe(
      "info",
    );
  });
});

describe("screen states", () => {
  it("LoadingState is a polite status with its label", () => {
    render(<LoadingState label="Loading things..." />);
    const status = screen.getByRole("status");
    expect(status.getAttribute("aria-live")).toBe("polite");
    expect(status.textContent).toBe("Loading things...");
  });

  it("EmptyState shows its title, description, action, and test ID", () => {
    render(
      <EmptyState
        testId="empty"
        title="Nothing here"
        description="Add one."
        action={<button type="button">Add</button>}
      />,
    );
    const empty = screen.getByTestId("empty");
    expect(within(empty).getByText("Nothing here")).toBeTruthy();
    expect(within(empty).getByText("Add one.")).toBeTruthy();
    expect(within(empty).getByRole("button", { name: "Add" })).toBeTruthy();
  });

  it("ErrorState offers Retry only with a retry function", () => {
    const retry = vi.fn();
    const { rerender } = render(<ErrorState testId="err" title="Could not load" onRetry={retry} />);
    const error = screen.getByTestId("err");
    expect(error.getAttribute("role")).toBe("alert");
    expect(error.textContent).toContain("Could not load");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
    rerender(<ErrorState title="Could not load" />);
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("PermissionDeniedState has default wording and accepts overrides", () => {
    const { rerender } = render(<PermissionDeniedState testId="denied" />);
    expect(screen.getByTestId("denied").textContent).toContain("Access denied");
    rerender(<PermissionDeniedState testId="denied" title="Permission denied" description="No." />);
    expect(screen.getByTestId("denied").textContent).toBe("Permission deniedNo.");
  });

  it("has no axe violations", async () => {
    const { container } = render(
      <>
        <LoadingState />
        <EmptyState title="Empty" />
        <ErrorState onRetry={() => undefined} />
        <PermissionDeniedState />
      </>,
    );
    expect((await axe(container)).violations).toEqual([]);
  });
});

describe("PageHeader, BrandMark, and SiteFooter", () => {
  it("PageHeader renders one h1 with its description, eyebrow, and actions", () => {
    render(
      <PageHeader
        title="Members"
        titleId="members-heading"
        description="Who belongs here."
        eyebrow={<span>Approved</span>}
        actions={<button type="button">Invite</button>}
      />,
    );
    const heading = screen.getByRole("heading", { level: 1, name: "Members" });
    expect(heading.id).toBe("members-heading");
    expect(screen.getByText("Who belongs here.")).toBeTruthy();
    expect(screen.getByText("Approved")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Invite" })).toBeTruthy();
  });

  it("BrandMark links home with an accessible name", () => {
    inRouter(<BrandMark />);
    expect(screen.getByRole("link", { name: "Joro home" }).getAttribute("href")).toBe("/");
  });

  it("SiteFooter is a contentinfo landmark with the current year and no links", () => {
    render(<SiteFooter />);
    const footer = screen.getByRole("contentinfo");
    expect(footer.textContent).toContain(`© ${new Date().getFullYear()} Joro`);
    expect(within(footer).queryAllByRole("link")).toEqual([]);
  });
});

describe("AuthLayout", () => {
  function renderAuth() {
    return inRouter(
      <AuthLayout
        title="Sign in to Joro"
        description="Welcome back."
        action={{ prompt: "New to Joro?", label: "Create account", to: "/sign-up" }}
      >
        <AuthField id="email" label="Email" hint="Your work email." error="Enter your email.">
          {(a11y) => <Input {...a11y} type="email" />}
        </AuthField>
      </AuthLayout>,
    );
  }

  it("has the brand header with one action, a titled card, and a footer", () => {
    renderAuth();
    expect(screen.getByRole("banner")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Joro home" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Create account" }).getAttribute("href")).toBe(
      "/sign-up",
    );
    expect(screen.getByRole("main")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Sign in to Joro" })).toBeTruthy();
    expect(screen.getByText("Welcome back.")).toBeTruthy();
    expect(screen.getByRole("contentinfo")).toBeTruthy();
  });

  it("AuthField wires the hint and error to the control", () => {
    renderAuth();
    const input = screen.getByLabelText("Email");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toBe("email-hint email-error");
    expect(document.getElementById("email-error")?.textContent).toBe("Enter your email.");
  });

  it("has no axe violations", async () => {
    const { container } = renderAuth();
    expect((await axe(container)).violations).toEqual([]);
  });
});

describe("landing and not-found pages", () => {
  function renderRoute(element: React.ReactElement) {
    const router = createMemoryRouter([{ path: "/", element }], { initialEntries: ["/"] });
    return render(<RouterProvider router={router} />);
  }

  it("landing has one h1, the three steps, and actions to sign up and sign in", () => {
    renderRoute(<HomeRoute />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    for (const link of screen.getAllByRole("link", { name: /Get started/ })) {
      expect(link.getAttribute("href")).toBe("/sign-up");
    }
  });

  it("landing shows no out-of-scope content or university wording", () => {
    const { container } = renderRoute(<HomeRoute />);
    expect(container.textContent).not.toMatch(
      /societ|club|pricing|free|testimonial|\$|bank balance|members checked/i,
    );
  });

  it("landing has no axe violations", async () => {
    const { container } = renderRoute(<HomeRoute />);
    expect((await axe(container)).violations).toEqual([]);
  });

  it("not-found keeps the back-home link inside the auth frame", () => {
    renderRoute(<NotFoundRoute />);
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to home" }).getAttribute("href")).toBe("/");
  });
});
