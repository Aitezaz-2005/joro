/** The Current_Organization is a UI preference. Only the ID is stored, and it carries no authority. */

export function storageKey(userId: string): string {
  return `joro.currentOrganization.${userId}`;
}

/** Returns `storedId` when listed, otherwise the first listed ID, otherwise null. */
export function resolveCurrentOrganization(
  storedId: string | null | undefined,
  items: readonly { id: string }[],
): string | null {
  if (storedId != null && items.some((item) => item.id === storedId)) return storedId;
  return items[0]?.id ?? null;
}

export function readStored(
  userId: string,
  storage: Pick<Storage, "getItem"> = window.localStorage,
): string | null {
  try {
    return storage.getItem(storageKey(userId));
  } catch {
    return null;
  }
}

/** Stores the ID, or removes the entry when `organizationId` is null. Storage failures are ignored. */
export function writeStored(
  userId: string,
  organizationId: string | null,
  storage: Pick<Storage, "setItem" | "removeItem"> = window.localStorage,
): void {
  try {
    if (organizationId === null) storage.removeItem(storageKey(userId));
    else storage.setItem(storageKey(userId), organizationId);
  } catch {
    // Storage may be unavailable (private mode, quota). The preference is optional.
  }
}
