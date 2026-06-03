export type TabKey = "floors" | "locate" | "navigate" | "settings";
export type Direction = "north" | "east" | "south" | "west";

export interface FloorNode {
  id: string;
  label: string;
  landmarkHint?: string;
  x: number;
  y: number;
  level: string;
}

export interface FloorEdge {
  from: string;
  to: string;
}

export interface FloorMapData {
  id: string;
  name: string;
  building: string;
  updatedAt: string;
  nodeCount: number;
  previewTone: "blue" | "green" | "orange";
  nodes: FloorNode[];
  edges: FloorEdge[];
}

export interface LocalizationResult {
  nodeId: string;
  nodeLabel: string;
  landmarkHint?: string;
  direction: Direction;
  confidence: number;
  explanation: string;
}

export interface RouteStep {
  id: string;
  instruction: string;
  detail: string;
  direction: "straight" | "left" | "right" | "arrive";
}

export interface RoutePlan {
  fromNodeId: string;
  toNodeId: string;
  path: string[];
  summary: string;
  steps: RouteStep[];
}
