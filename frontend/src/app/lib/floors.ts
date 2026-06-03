import { useEffect, useMemo, useState } from "react";
import { getBuildings as getMockBuildings, getFloorById as getMockFloorById, getFloorsByBuilding as getMockFloorsByBuilding, mockFloors, type Floor as MockFloor } from "../data/mockData";
import { listFloors as listBackendFloors, resolveApiUrl, type BackendFloorRecord } from "./api";

export interface AppFloor {
  id: string;
  buildingName: string;
  name: string;
  levelLabel: string;
  imageUrl?: string;
  metersPerPixel?: number | null;
  nodes: MockFloor["nodes"];
}

function backendFloorToAppFloor(floor: BackendFloorRecord): AppFloor {
  return {
    id: floor.floor_id,
    buildingName: floor.building_name || "Unknown Building",
    name: floor.name,
    levelLabel: floor.level_label || floor.name,
    imageUrl: floor.floorplan_url ? resolveApiUrl(floor.floorplan_url) : undefined,
    metersPerPixel: floor.meters_per_pixel,
    nodes: [],
  };
}

function mergeFloors(backendFloors: BackendFloorRecord[]): AppFloor[] {
  const merged = new Map<string, AppFloor>();
  for (const floor of mockFloors) {
    merged.set(floor.id, floor);
  }
  for (const floor of backendFloors) {
    const mapped = backendFloorToAppFloor(floor);
    const existing = merged.get(mapped.id);
    merged.set(
      mapped.id,
      existing
        ? {
            ...mapped,
            nodes: existing.nodes,
          }
        : mapped,
    );
  }
  return Array.from(merged.values());
}

export function useAvailableFloors() {
  const [backendFloors, setBackendFloors] = useState<BackendFloorRecord[]>([]);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      listBackendFloors()
        .then((floors) => {
          if (!cancelled) setBackendFloors(floors);
        })
        .catch(() => {
          if (!cancelled) setBackendFloors([]);
        });

    load();
    const handleFloorsChanged = () => {
      load();
    };
    window.addEventListener("ogen_floors_changed", handleFloorsChanged);

    return () => {
      cancelled = true;
      window.removeEventListener("ogen_floors_changed", handleFloorsChanged);
    };
  }, []);

  const floors = useMemo(() => mergeFloors(backendFloors), [backendFloors]);
  return { floors };
}

export function getBuildings(floors: AppFloor[]): string[] {
  return [...new Set(floors.map((floor) => floor.buildingName))];
}

export function getFloorsByBuilding(floors: AppFloor[], buildingName: string): AppFloor[] {
  return floors.filter((floor) => floor.buildingName === buildingName);
}

export function getFloorById(floors: AppFloor[], id: string): AppFloor | undefined {
  return floors.find((floor) => floor.id === id);
}

export function getFallbackMockFloor(id: string) {
  return getMockFloorById(id);
}

export function getFallbackMockBuildings() {
  return getMockBuildings();
}

export function getFallbackMockFloorsByBuilding(buildingName: string) {
  return getMockFloorsByBuilding(buildingName);
}
