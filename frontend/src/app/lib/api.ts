const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export interface ApiResponse<T> {
  status: "ok";
  data: T;
}

export interface ExtractedRoom {
  id: string;
  label: string;
  type: string;
  text: string;
  polygon: Array<{ x: number; y: number }>;
  confidence: number | null;
}

export interface RoomExtractionData {
  floor_id: string;
  image: {
    width: number;
    height: number;
  };
  rooms: ExtractedRoom[];
  warnings: string[];
}

export interface CreateFloorData {
  floor_id: string;
  name: string;
  index_name: string;
  meters_per_pixel: number | null;
  status: "created" | "updated";
}

export interface LocalizationApiResult {
  floor_id: string;
  query_filename: string;
  prediction: {
    node_id: string;
    location: string;
    facing_direction: string;
    reasoning: string;
    full_answer: string;
  };
  top_candidates: Array<{
    floor_id: string;
    node_key: string;
    node_id: string;
    location: string | number;
    direction: string;
    score: number;
    filename: string;
  }>;
  distance: null | {
    distance_m: number | null;
    relative_location: string;
    confidence: number | null;
    reason: string;
    key_cues: string[];
  };
}

export interface NavigationPlanApiResult {
  floor_id: string;
  overview: string;
  route: {
    start_node_id: string;
    target: {
      kind: "node" | "point";
      node_id: string | null;
      point: { x: number; y: number } | null;
      label: string;
    };
    waypoints: string[];
    total_graph_distance_m: number;
    segments: Array<{
      from_node_id: string;
      to_node_id: string;
      edge_id: string;
      direction: string;
      direction_code: string;
      distance_m: number;
      approx_steps: number;
      turn_hint: string;
    }>;
    final_approach: null | {
      from_node_id: string;
      target_point: { x: number; y: number };
      direction_hint: string;
      map_distance_units: number;
      distance_m: number | null;
      instruction: string;
    };
  };
  steps: Array<{
    sequence: number;
    instruction: string;
    from_node_id: string | null;
    to_node_id: string | null;
    direction: string | null;
    distance_m: number | null;
    approx_steps: number | null;
    turn_hint: string | null;
  }>;
}

export interface BackendFloorRecord {
  floor_id: string;
  name: string;
  building_name: string | null;
  level_label: string | null;
  index_name: string;
  meters_per_pixel: number | null;
  has_floorplan: boolean;
  floorplan_url: string | null;
}

export function resolveApiUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${API_BASE_URL}${path}`;
}

export interface BackendGraphNode {
  id: string;
  location?: number;
  type?: string;
  corridors?: string[];
  x: number;
  y: number;
}

export interface BackendGraphEdge {
  id: string;
  a: string;
  b: string;
  corridor?: string;
  len: number;
  dir: string;
}

export interface BackendFloorGraph {
  frame?: Record<string, string>;
  meters_per_pixel?: number;
  nodes: Record<string, BackendGraphNode>;
  edges: BackendGraphEdge[];
}

export interface CreateNodeResponse {
  floor_id: string;
  node_id: string;
  location: number;
  capture_required: string[];
  status: "created";
}

export interface DeleteNodeResponse {
  floor_id: string;
  node_id: string;
  graph_node_deleted: boolean;
  incident_edges_deleted: number;
  images_deleted: string[];
  descriptions_deleted: string[];
  renumbered_nodes: Record<string, string>;
}

export interface CaptureSessionData {
  floor_id: string;
  node_id: string;
  required_directions: string[];
  captured_directions: string[];
  next_direction: string | null;
  instructions: string[];
  status: "in_progress" | "complete";
}

export interface SuggestedPointData {
  id: string;
  x: number;
  y: number;
  kind: string;
  score: number;
}

export interface PointSuggestionData {
  floor_id: string;
  image: {
    width: number;
    height: number;
  };
  points: SuggestedPointData[];
  warnings: string[];
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function parseResponse<T>(response: Response): Promise<T> {
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const message = payload?.detail?.message ?? payload?.message ?? "Request failed.";
    throw new ApiError(message, response.status);
  }
  return payload as T;
}

export async function createFloor(payload: {
  floorId: string;
  name: string;
  buildingName?: string;
  levelLabel?: string;
  metersPerPixel?: number;
  floorplan: File;
}): Promise<CreateFloorData> {
  const formData = new FormData();
  formData.append("floor_id", payload.floorId);
  formData.append("name", payload.name);
  if (payload.buildingName) formData.append("building_name", payload.buildingName);
  if (payload.levelLabel) formData.append("level_label", payload.levelLabel);
  if (payload.metersPerPixel != null) {
    formData.append("meters_per_pixel", String(payload.metersPerPixel));
  }
  formData.append("floorplan", payload.floorplan);

  const response = await fetch(resolveApiUrl("/v1/floors"), {
    method: "POST",
    body: formData,
  });
  return parseResponse<CreateFloorData>(response);
}

export async function updateFloor(
  floorId: string,
  payload: {
    name?: string;
    buildingName?: string;
    levelLabel?: string;
    metersPerPixel?: number;
    floorplan?: File | null;
  },
): Promise<CreateFloorData> {
  const formData = new FormData();
  if (payload.name != null) formData.append("name", payload.name);
  if (payload.buildingName != null) formData.append("building_name", payload.buildingName);
  if (payload.levelLabel != null) formData.append("level_label", payload.levelLabel);
  if (payload.metersPerPixel != null) {
    formData.append("meters_per_pixel", String(payload.metersPerPixel));
  }
  if (payload.floorplan) {
    formData.append("floorplan", payload.floorplan);
  }

  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}`), {
    method: "PUT",
    body: formData,
  });
  return parseResponse<CreateFloorData>(response);
}

export async function localizeFromImage(
  floorId: string,
  payload: { image: File; includeDistance?: boolean },
): Promise<LocalizationApiResult> {
  const formData = new FormData();
  formData.append("image", payload.image);
  formData.append("include_distance", payload.includeDistance ? "true" : "false");

  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/localize`), {
    method: "POST",
    body: formData,
  });
  const parsed = await parseResponse<ApiResponse<LocalizationApiResult>>(response);
  return parsed.data;
}

export async function navigateFromKnownLocation(
  floorId: string,
  payload: {
    currentNodeId: string;
    currentFacingDirection?: string | null;
    targetNodeId: string;
    targetLabel?: string;
  },
): Promise<NavigationPlanApiResult> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/navigate/known`), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      current_node_id: payload.currentNodeId,
      current_facing_direction: payload.currentFacingDirection ?? null,
      target: {
        kind: "node",
        node_id: payload.targetNodeId,
        label: payload.targetLabel ?? "destination",
      },
    }),
  });
  const parsed = await parseResponse<ApiResponse<NavigationPlanApiResult>>(response);
  return parsed.data;
}

export async function extractFloorRooms(floorId: string): Promise<RoomExtractionData> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/rooms/extract`), {
    method: "POST",
  });
  const payload = await parseResponse<ApiResponse<RoomExtractionData>>(response);
  return payload.data;
}

export async function getFloorRooms(floorId: string): Promise<RoomExtractionData> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/rooms`));
  const payload = await parseResponse<ApiResponse<RoomExtractionData>>(response);
  return payload.data;
}

export async function listFloors(): Promise<BackendFloorRecord[]> {
  const response = await fetch(resolveApiUrl("/v1/floors"));
  const payload = await parseResponse<ApiResponse<{ floors: BackendFloorRecord[] }>>(response);
  return payload.data.floors;
}

export async function getFloorGraph(floorId: string): Promise<BackendFloorGraph> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/graph`));
  const payload = await parseResponse<ApiResponse<BackendFloorGraph>>(response);
  return payload.data;
}

export async function createFloorNode(
  floorId: string,
  payload: { x: number; y: number; type?: string; corridors?: string[] },
): Promise<CreateNodeResponse> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/nodes`), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      x: payload.x,
      y: payload.y,
      type: payload.type ?? "location",
      corridors: payload.corridors ?? [],
    }),
  });
  return parseResponse<CreateNodeResponse>(response);
}

export async function updateFloorNode(
  floorId: string,
  nodeId: string,
  payload: { x: number; y: number },
): Promise<BackendGraphNode> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/nodes/${nodeId}`), {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      x: payload.x,
      y: payload.y,
    }),
  });
  const parsed = await parseResponse<ApiResponse<BackendGraphNode>>(response);
  return parsed.data;
}

export async function getNodeCaptureSession(
  floorId: string,
  nodeId: string,
): Promise<CaptureSessionData> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/nodes/${nodeId}/capture-session`), {
    method: "POST",
  });
  return parseResponse<CaptureSessionData>(response);
}

export async function suggestFloorPoints(floorId: string): Promise<PointSuggestionData> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/points/suggest`), {
    method: "POST",
  });
  const parsed = await parseResponse<ApiResponse<PointSuggestionData>>(response);
  return parsed.data;
}

export async function createFloorEdge(
  floorId: string,
  payload: {
    a: string;
    b: string;
    directionCode: "N" | "S" | "E" | "W";
    lengthM: number;
    corridor?: string;
    bidirectional?: boolean;
  },
): Promise<BackendGraphEdge[]> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/edges`), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      a: payload.a,
      b: payload.b,
      direction_code: payload.directionCode,
      length_m: payload.lengthM,
      corridor: payload.corridor ?? "",
      bidirectional: payload.bidirectional ?? true,
    }),
  });
  const parsed = await parseResponse<ApiResponse<{ edges: BackendGraphEdge[] }>>(response);
  return parsed.data.edges;
}

export async function deleteFloorEdge(floorId: string, edgeId: string): Promise<void> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/edges/${edgeId}`), {
    method: "DELETE",
  });
  await parseResponse<ApiResponse<Record<string, unknown>>>(response);
}

export async function deleteFloorNode(floorId: string, nodeId: string): Promise<DeleteNodeResponse> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/nodes/${nodeId}`), {
    method: "DELETE",
  });
  const parsed = await parseResponse<ApiResponse<DeleteNodeResponse>>(response);
  return parsed.data;
}

export async function deleteFloor(floorId: string): Promise<void> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}`), {
    method: "DELETE",
  });
  await parseResponse<ApiResponse<Record<string, unknown>>>(response);
}

export async function saveFloorRooms(
  floorId: string,
  payload: {
    image_width: number;
    image_height: number;
    rooms: ExtractedRoom[];
    warnings: string[];
  },
): Promise<RoomExtractionData> {
  const response = await fetch(resolveApiUrl(`/v1/floors/${floorId}/rooms`), {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  const parsed = await parseResponse<ApiResponse<RoomExtractionData>>(response);
  return parsed.data;
}
