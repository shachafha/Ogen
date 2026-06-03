export const ADMIN_STORAGE_KEY = "ogen_is_admin";

export function isAdminMode() {
  return window.localStorage.getItem(ADMIN_STORAGE_KEY) === "true";
}

export function setAdminMode(enabled: boolean) {
  window.localStorage.setItem(ADMIN_STORAGE_KEY, String(enabled));
  window.dispatchEvent(new Event("ogen_admin_changed"));
}
