/** Paused version 1 features. All hidden. Code and tests are kept; only visibility is off. */
export const features = Object.freeze({
  customRoles: false,
  memberApplications: false,
  finance: false,
  documents: false,
  announcements: false,
  paidPayments: false,
  advancedDashboards: false,
});

export type FeatureName = keyof typeof features;

export function isEnabled(name: FeatureName): boolean {
  return features[name];
}
