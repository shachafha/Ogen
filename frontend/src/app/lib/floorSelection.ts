export const SELECTED_FLOOR_STORAGE_KEY = "ogen_selected_floor_id";

export function getSelectedFloorId() {
  return window.localStorage.getItem(SELECTED_FLOOR_STORAGE_KEY);
}

export function setSelectedFloorId(floorId: string) {
  window.localStorage.setItem(SELECTED_FLOOR_STORAGE_KEY, floorId);
}
