import { createBrowserRouter, createMemoryRouter, type RouteObject } from "react-router";

import { PublicOnly, RequireAuth } from "@/components/route-guard";
import { ForgotPasswordRoute } from "@/routes/forgot-password";
import { HomeRoute } from "@/routes/home";
import { InvitationAcceptRoute } from "@/routes/invitation-accept";
import { MembersInvitationsRoute } from "@/routes/members-invitations";
import { MembersLayoutRoute } from "@/routes/members-layout";
import { MembersRoute } from "@/routes/members";
import { MembershipApplicationsRoute } from "@/routes/membership-applications";
import { NotFoundRoute } from "@/routes/not-found";
import { OrganizationJoinRoute } from "@/routes/organization-join";
import { RolesRoute } from "@/routes/roles";
import { OrganizationHomeRoute } from "@/routes/organization-home";
import { OrganizationLayoutRoute } from "@/routes/organization-layout";
import { OrganizationNewRoute } from "@/routes/organization-new";
import { OrganizationsRoute } from "@/routes/organizations";
import { PlatformOrganizationsRoute } from "@/routes/platform-organizations";
import { ProfileRoute } from "@/routes/profile";
import { ResetPasswordRoute } from "@/routes/reset-password";
import { SignInRoute } from "@/routes/sign-in";
import { SignUpRoute } from "@/routes/sign-up";
import { VerifyEmailRoute } from "@/routes/verify-email";

export const routes: RouteObject[] = [
  { path: "/", element: <HomeRoute /> },
  {
    element: <PublicOnly />,
    children: [
      { path: "/sign-in", element: <SignInRoute /> },
      { path: "/sign-up", element: <SignUpRoute /> },
      { path: "/forgot-password", element: <ForgotPasswordRoute /> },
    ],
  },
  { path: "/reset-password", element: <ResetPasswordRoute /> },
  { path: "/verify-email", element: <VerifyEmailRoute /> },
  {
    element: <RequireAuth />,
    children: [
      { path: "/profile", element: <ProfileRoute /> },
      { path: "/organizations", element: <OrganizationsRoute /> },
      { path: "/organizations/new", element: <OrganizationNewRoute /> },
      { path: "/organizations/join", element: <OrganizationJoinRoute /> },
      {
        path: "/organizations/:organizationId",
        element: <OrganizationLayoutRoute />,
        children: [
          { index: true, element: <OrganizationHomeRoute /> },
          {
            path: "members",
            element: <MembersLayoutRoute />,
            children: [
              { index: true, element: <MembersRoute /> },
              { path: "applications", element: <MembershipApplicationsRoute /> },
              { path: "invitations", element: <MembersInvitationsRoute /> },
              { path: "roles", element: <RolesRoute /> },
            ],
          },
        ],
      },
      { path: "/invitations/accept", element: <InvitationAcceptRoute /> },
      { path: "/platform/organizations", element: <PlatformOrganizationsRoute /> },
    ],
  },
  { path: "*", element: <NotFoundRoute /> },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

export function createTestRouter(initialEntries: string[] = ["/"]) {
  return createMemoryRouter(routes, { initialEntries });
}
