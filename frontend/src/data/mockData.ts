import type { FloorMapData, LocalizationResult, RoutePlan } from "../types";

export const floors: FloorMapData[] = [
  {
    id: "lighthouse_3",
    name: "Lighthouse Center",
    building: "Level 3",
    updatedAt: "Updated today",
    nodeCount: 18,
    previewTone: "blue",
    nodes: [
      { id: "node_1", label: "Point 1", landmarkHint: "elevator lobby", x: 16, y: 72, level: "3" },
      { id: "node_2", label: "Point 2", landmarkHint: "main corridor", x: 34, y: 72, level: "3" },
      { id: "node_3", label: "Point 3", landmarkHint: "north junction", x: 52, y: 58, level: "3" },
      { id: "node_4", label: "Point 4", landmarkHint: "Room 314", x: 72, y: 58, level: "3" },
      { id: "node_5", label: "Point 5", landmarkHint: "quiet lounge", x: 52, y: 34, level: "3" }
    ],
    edges: [
      { from: "node_1", to: "node_2" },
      { from: "node_2", to: "node_3" },
      { from: "node_3", to: "node_4" },
      { from: "node_3", to: "node_5" }
    ]
  },
  {
    id: "atrium_1",
    name: "Atrium Clinic",
    building: "Ground floor",
    updatedAt: "Updated Mar 31",
    nodeCount: 24,
    previewTone: "green",
    nodes: [
      { id: "node_1", label: "Point 1", landmarkHint: "reception", x: 18, y: 66, level: "1" },
      { id: "node_2", label: "Point 2", landmarkHint: "waiting area", x: 42, y: 66, level: "1" },
      { id: "node_3", label: "Point 3", landmarkHint: "pharmacy hall", x: 66, y: 66, level: "1" }
    ],
    edges: [
      { from: "node_1", to: "node_2" },
      { from: "node_2", to: "node_3" }
    ]
  },
  {
    id: "library_2",
    name: "Public Library",
    building: "Level 2",
    updatedAt: "Updated Mar 22",
    nodeCount: 13,
    previewTone: "orange",
    nodes: [
      { id: "node_1", label: "Point 1", landmarkHint: "stairs", x: 24, y: 40, level: "2" },
      { id: "node_2", label: "Point 2", landmarkHint: "study row", x: 54, y: 40, level: "2" },
      { id: "node_3", label: "Point 3", landmarkHint: "Desk B", x: 78, y: 64, level: "2" }
    ],
    edges: [
      { from: "node_1", to: "node_2" },
      { from: "node_2", to: "node_3" }
    ]
  }
];

export const localizationResult: LocalizationResult = {
  nodeId: "node_3",
  nodeLabel: "Point 3",
  landmarkHint: "north junction",
  direction: "east",
  confidence: 0.86,
  explanation: "EXIT sign, glass wall, and corridor angle match point 3 facing east. Nearby place names are hints, not guaranteed labels."
};

export const knownRoute: RoutePlan = {
  fromNodeId: "node_3",
  toNodeId: "node_4",
  path: ["node_3", "node_4"],
  summary: "About 12 meters. One corridor segment.",
  steps: [
    {
      id: "step_1",
      instruction: "Continue east",
      detail: "Follow the main corridor for about 16 steps.",
      direction: "straight"
    },
    {
      id: "step_2",
      instruction: "Arrive at point 4",
      detail: "The destination is on your right. Nearby: Room 314.",
      direction: "arrive"
    }
  ]
};

export const unknownRoute: RoutePlan = {
  fromNodeId: "node_3",
  toNodeId: "node_5",
  path: ["node_3", "node_5"],
  summary: "Found your position, then guided north for about 18 meters.",
  steps: [
    {
      id: "step_1",
      instruction: "Turn left",
      detail: "Face north from the junction.",
      direction: "left"
    },
    {
      id: "step_2",
      instruction: "Continue north",
      detail: "Move straight for about 24 steps.",
      direction: "straight"
    },
    {
      id: "step_3",
      instruction: "Arrive at point 5",
      detail: "Stop near the opening on your left. Nearby: quiet lounge.",
      direction: "arrive"
    }
  ]
};
