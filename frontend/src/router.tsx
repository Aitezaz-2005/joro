import type { ComponentType } from "react";
import {
  createBrowserRouter,
  createMemoryRouter,
  Navigate,
  useParams,
  type RouteObject,
} from "react-router";
import { PublicOnly, RequireAuth } from "@/components/route-guard";
import { isEnabled } from "@/lib/features";

/** Route `lazy` loader for one named export: every route module becomes its own chunk. */
function lazyRoute<K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) {
  return async () => ({ Component: (await load())[name] });
}

/** Old public event address. Keeps existing links working. */
function LegacyPublicEventRedirect() {
  const { slug = "", eventId = "" } = useParams();
  return (
    <Navigate replace to={`/s/${encodeURIComponent(slug)}/events/${encodeURIComponent(eventId)}`} />
  );
}

/** Paused features: their routes exist only while the flag is on, otherwise the not-found route answers. */
const pausedOrganizationRoutes: RouteObject[] = [
  ...(isEnabled("memberApplications")
    ? [
        {
          path: "members/applications",
          lazy: lazyRoute(
            () => import("@/routes/membership-applications"),
            "MembershipApplicationsRoute",
          ),
        },
      ]
    : []),
  ...(isEnabled("customRoles")
    ? [
        {
          path: "members/roles",
          lazy: lazyRoute(() => import("@/routes/roles"), "RolesRoute"),
        },
        {
          path: "members/invitations",
          lazy: lazyRoute(() => import("@/routes/members-invitations"), "MembersInvitationsRoute"),
        },
      ]
    : []),
];

const pausedAccountRoutes: RouteObject[] = isEnabled("memberApplications")
  ? [
      {
        path: "/organizations/join",
        lazy: lazyRoute(() => import("@/routes/organization-join"), "OrganizationJoinRoute"),
      },
    ]
  : [];

export const routes: RouteObject[] = [
  { path: "/", lazy: lazyRoute(() => import("@/routes/home"), "HomeRoute") },
  { path: "/explore", lazy: lazyRoute(() => import("@/routes/explore"), "ExploreRoute") },
  {
    path: "/s/:slug",
    lazy: lazyRoute(() => import("@/routes/organization-page"), "OrganizationPageRoute"),
  },
  {
    path: "/s/:slug/events/:eventId",
    lazy: lazyRoute(() => import("@/routes/public-event"), "PublicEventRoute"),
  },
  {
    path: "/s/:slug/events/:eventId/register",
    lazy: lazyRoute(() => import("@/routes/event-register"), "EventRegisterRoute"),
  },
  { path: "/public/:slug/events/:eventId", element: <LegacyPublicEventRedirect /> },
  {
    // The token is in the URL fragment (`/tickets#<token>`), never sent to the web host.
    path: "/tickets",
    lazy: lazyRoute(() => import("@/routes/ticket-page"), "TicketPageRoute"),
  },
  {
    // Old links. The page moves the token into the fragment.
    path: "/tickets/:token",
    lazy: lazyRoute(() => import("@/routes/ticket-page"), "TicketPageRoute"),
  },
  {
    path: "/my-tickets",
    lazy: lazyRoute(() => import("@/routes/my-tickets"), "MyTicketsRoute"),
  },
  {
    element: <PublicOnly />,
    children: [
      { path: "/sign-in", lazy: lazyRoute(() => import("@/routes/sign-in"), "SignInRoute") },
      { path: "/sign-up", lazy: lazyRoute(() => import("@/routes/sign-up"), "SignUpRoute") },
      {
        path: "/forgot-password",
        lazy: lazyRoute(() => import("@/routes/forgot-password"), "ForgotPasswordRoute"),
      },
    ],
  },
  {
    path: "/reset-password",
    lazy: lazyRoute(() => import("@/routes/reset-password"), "ResetPasswordRoute"),
  },
  {
    path: "/verify-email",
    lazy: lazyRoute(() => import("@/routes/verify-email"), "VerifyEmailRoute"),
  },
  {
    element: <RequireAuth />,
    children: [
      { path: "/profile", lazy: lazyRoute(() => import("@/routes/profile"), "ProfileRoute") },
      {
        path: "/organizations",
        lazy: lazyRoute(() => import("@/routes/organizations"), "OrganizationsRoute"),
      },
      {
        path: "/organizations/new",
        lazy: lazyRoute(() => import("@/routes/organization-new"), "OrganizationNewRoute"),
      },
      ...pausedAccountRoutes,
      {
        path: "/organizations/:organizationId",
        lazy: lazyRoute(() => import("@/routes/organization-layout"), "OrganizationLayoutRoute"),
        children: [
          {
            index: true,
            lazy: lazyRoute(() => import("@/routes/organization-home"), "OrganizationHomeRoute"),
          },
          {
            path: "events",
            lazy: lazyRoute(() => import("@/routes/events"), "EventsRoute"),
          },
          {
            path: "events/new",
            lazy: lazyRoute(() => import("@/routes/event-form"), "EventFormRoute"),
          },
          {
            path: "events/:eventId",
            lazy: lazyRoute(() => import("@/routes/event-detail"), "EventDetailRoute"),
          },
          {
            path: "events/:eventId/edit",
            lazy: lazyRoute(() => import("@/routes/event-form"), "EventFormRoute"),
          },
          {
            path: "events/:eventId/registrations",
            lazy: lazyRoute(
              () => import("@/routes/event-registrations"),
              "EventRegistrationsRoute",
            ),
          },
          {
            path: "events/:eventId/attendance",
            lazy: lazyRoute(() => import("@/routes/event-attendance"), "EventAttendanceRoute"),
          },
          {
            path: "members",
            lazy: lazyRoute(() => import("@/routes/team"), "TeamRoute"),
          },
          ...pausedOrganizationRoutes,
        ],
      },
      {
        path: "/invitations/accept",
        lazy: lazyRoute(() => import("@/routes/invitation-accept"), "InvitationAcceptRoute"),
      },
      {
        path: "/platform/organizations",
        lazy: lazyRoute(
          () => import("@/routes/platform-organizations"),
          "PlatformOrganizationsRoute",
        ),
      },
    ],
  },
  { path: "*", lazy: lazyRoute(() => import("@/routes/not-found"), "NotFoundRoute") },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

export function createTestRouter(initialEntries: string[] = ["/"]) {
  return createMemoryRouter(routes, { initialEntries });
}
