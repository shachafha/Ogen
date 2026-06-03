import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Upload, Camera, Trash2, CheckCircle2, Shield } from "lucide-react";
import { useNavigate, useParams } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { isAdminMode } from "../lib/admin";
import { HamburgerMenu } from "../components/HamburgerMenu";
import {
  createFloor,
  createFloorEdge,
  createFloorNode,
  deleteFloorEdge,
  deleteFloorNode,
  getNodeCaptureSession,
  suggestFloorPoints,
  updateFloor,
  updateFloorNode,
  type BackendGraphEdge,
  type BackendFloorGraph,
  type ExtractedRoom,
} from "../lib/api";
import { setSelectedFloorId } from "../lib/floorSelection";
import { useFloorGraph } from "../hooks/useFloorGraph";
import { getBuildings, getFloorById, useAvailableFloors } from "../lib/floors";

type CreationStep = "upload" | "define-points" | "define-graph" | "add-images" | "complete";
type CaptureDirection = "north" | "south" | "east" | "west";

interface Point {
  id: string;
  name: string;
  x: number;
  y: number;
  images: Partial<Record<CaptureDirection, string>>;
}

interface ImageDimensions {
  width: number;
  height: number;
}

interface CalibrationPoint {
  x: number;
  y: number;
}

interface DisplayEdge {
  id: string;
  a: string;
  b: string;
  len: number;
  dir: string;
  edgeIds: string[];
}

const steps: Array<{ key: CreationStep; label: string }> = [
  { key: "upload", label: "Details" },
  { key: "define-points", label: "Points" },
  { key: "define-graph", label: "Graph" },
  { key: "add-images", label: "Photos" },
  { key: "complete", label: "Done" },
];

const directions: CaptureDirection[] = ["north", "east", "south", "west"];

function labelForPoint(index: number) {
  return `Point ${index + 1}`;
}

function labelForNodeId(nodeId: string) {
  const match = /^node_(\d+)$/i.exec(nodeId);
  return match ? `Point ${match[1]}` : nodeId;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

function slugifyFloorId(value: string) {
  const slug = value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return slug || `floor_${Date.now()}`;
}

function renumberPoints(points: Point[]) {
  return points.map((point, index) => ({
    ...point,
    name: labelForPoint(index),
  }));
}

function isPointComplete(point: Point) {
  return directions.every((direction) => Boolean(point.images[direction]));
}

function getContainedImageFrame(
  containerWidth: number,
  containerHeight: number,
  imageWidth: number,
  imageHeight: number,
) {
  const imageAspect = imageWidth / imageHeight;
  const containerAspect = containerWidth / containerHeight;

  if (imageAspect > containerAspect) {
    const width = containerWidth;
    const height = width / imageAspect;
    return {
      left: 0,
      top: (containerHeight - height) / 2,
      width,
      height,
    };
  }

  const height = containerHeight;
  const width = height * imageAspect;
  return {
    left: (containerWidth - width) / 2,
    top: 0,
    width,
    height,
  };
}

function getEdgeDirectionCode(a: Point, b: Point): "N" | "S" | "E" | "W" {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  if (Math.abs(dx) >= Math.abs(dy)) {
    return dx >= 0 ? "E" : "W";
  }
  return dy >= 0 ? "S" : "N";
}

function normalizeDisplayEdges(edges: BackendGraphEdge[]): DisplayEdge[] {
  const grouped = new Map<string, DisplayEdge>();

  edges.forEach((edge) => {
    const [start, end] = [edge.a, edge.b].sort();
    const key = `${start}::${end}`;
    const existing = grouped.get(key);
    if (existing) {
      existing.edgeIds.push(edge.id);
      if (!existing.len && edge.len) existing.len = edge.len;
      return;
    }
    grouped.set(key, {
      id: key,
      a: start,
      b: end,
      len: edge.len,
      dir: edge.dir,
      edgeIds: [edge.id],
    });
  });

  return [...grouped.values()];
}

function getNormalizedDisplayEdgeId(aId: string, bId: string) {
  return [aId, bId].sort().join("::");
}

function countConnectionsByNode(edges: DisplayEdge[]) {
  const counts = new Map<string, number>();
  edges.forEach((edge) => {
    counts.set(edge.a, (counts.get(edge.a) ?? 0) + 1);
    counts.set(edge.b, (counts.get(edge.b) ?? 0) + 1);
  });
  return counts;
}

function getPointPixelCoordinates(point: Point, imageWidth: number, imageHeight: number) {
  return {
    x: (point.x / 100) * imageWidth,
    y: (point.y / 100) * imageHeight,
  };
}

function distancePointToSegment(
  point: { x: number; y: number },
  start: { x: number; y: number },
  end: { x: number; y: number },
) {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const lengthSquared = dx * dx + dy * dy;

  if (lengthSquared === 0) {
    return Math.hypot(point.x - start.x, point.y - start.y);
  }

  const t = Math.min(
    Math.max(((point.x - start.x) * dx + (point.y - start.y) * dy) / lengthSquared, 0),
    1,
  );
  const projection = {
    x: start.x + t * dx,
    y: start.y + t * dy,
  };
  return Math.hypot(point.x - projection.x, point.y - projection.y);
}

function pointInPolygon(point: { x: number; y: number }, polygon: Array<{ x: number; y: number }>) {
  let inside = false;

  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const xi = polygon[i].x;
    const yi = polygon[i].y;
    const xj = polygon[j].x;
    const yj = polygon[j].y;

    const intersects =
      yi > point.y !== yj > point.y &&
      point.x < ((xj - xi) * (point.y - yi)) / ((yj - yi) || Number.EPSILON) + xi;

    if (intersects) {
      inside = !inside;
    }
  }

  return inside;
}

function estimateRoomCrossingCount(
  rooms: ExtractedRoom[],
  start: { x: number; y: number },
  end: { x: number; y: number },
) {
  const blockingRooms = rooms.filter((room) => {
    const normalizedType = room.type.trim().toLowerCase();
    return normalizedType !== "circulation" && normalizedType !== "open_area";
  });

  if (blockingRooms.length === 0) {
    return 0;
  }

  const length = Math.max(Math.hypot(end.x - start.x, end.y - start.y), 1);
  const samples = Math.max(Math.ceil(length / 10), 18);
  let crossings = 0;

  blockingRooms.forEach((room) => {
    for (let index = 1; index < samples; index += 1) {
      const t = index / samples;
      const sample = {
        x: start.x + (end.x - start.x) * t,
        y: start.y + (end.y - start.y) * t,
      };
      if (pointInPolygon(sample, room.polygon)) {
        crossings += 1;
        break;
      }
    }
  });

  return crossings;
}

function normalizeAxisAngle(angleRadians: number) {
  const halfTurn = Math.PI;
  let normalized = angleRadians % halfTurn;
  if (normalized < 0) {
    normalized += halfTurn;
  }
  return normalized;
}

function angleDifference(a: number, b: number) {
  const halfTurn = Math.PI;
  const diff = Math.abs(a - b) % halfTurn;
  return Math.min(diff, halfTurn - diff);
}

function estimateDominantCorridorAngle(points: Point[], imageWidth: number, imageHeight: number) {
  if (points.length < 2) {
    return 0;
  }

  const binCount = 18;
  const histogram = new Array<number>(binCount).fill(0);
  const diagonal = Math.hypot(imageWidth, imageHeight);
  const maxPairDistance = diagonal * 0.22;

  for (let i = 0; i < points.length; i += 1) {
    for (let j = i + 1; j < points.length; j += 1) {
      const a = getPointPixelCoordinates(points[i], imageWidth, imageHeight);
      const b = getPointPixelCoordinates(points[j], imageWidth, imageHeight);
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const distance = Math.hypot(dx, dy);
      if (distance === 0 || distance > maxPairDistance) {
        continue;
      }

      const angle = normalizeAxisAngle(Math.atan2(dy, dx));
      const binIndex = Math.min(
        binCount - 1,
        Math.floor((angle / Math.PI) * binCount),
      );
      histogram[binIndex] += 1 / Math.max(distance, 1);
    }
  }

  let dominantBinIndex = 0;
  for (let index = 1; index < histogram.length; index += 1) {
    if (histogram[index] > histogram[dominantBinIndex]) {
      dominantBinIndex = index;
    }
  }

  return ((dominantBinIndex + 0.5) / binCount) * Math.PI;
}

function getAxisProjectionScore(dx: number, dy: number, axisAngle: number) {
  const distance = Math.hypot(dx, dy);
  if (distance === 0) {
    return { alignment: 0, axis: "primary" as const, axisComponent: 0, crossComponent: 0 };
  }

  const primaryAxis = { x: Math.cos(axisAngle), y: Math.sin(axisAngle) };
  const secondaryAxis = { x: -primaryAxis.y, y: primaryAxis.x };
  const primaryComponent = dx * primaryAxis.x + dy * primaryAxis.y;
  const secondaryComponent = dx * secondaryAxis.x + dy * secondaryAxis.y;
  const primaryAlignment = Math.abs(primaryComponent) / distance;
  const secondaryAlignment = Math.abs(secondaryComponent) / distance;

  if (primaryAlignment >= secondaryAlignment) {
    return {
      alignment: primaryAlignment,
      axis: "primary" as const,
      axisComponent: primaryComponent,
      crossComponent: secondaryComponent,
    };
  }

  return {
    alignment: secondaryAlignment,
    axis: "secondary" as const,
    axisComponent: secondaryComponent,
    crossComponent: primaryComponent,
  };
}

function remapNodeId(nodeId: string, renumberedNodes: Record<string, string>) {
  return renumberedNodes[nodeId] ?? nodeId;
}

function applyNodeRenumberingToPoints(points: Point[], renumberedNodes: Record<string, string>) {
  return renumberPoints(
    points
      .map((point) => ({
        ...point,
        id: remapNodeId(point.id, renumberedNodes),
      }))
      .sort((a, b) => {
        const aLocation = Number.parseInt(a.id.replace("node_", ""), 10);
        const bLocation = Number.parseInt(b.id.replace("node_", ""), 10);
        return aLocation - bLocation;
      }),
  );
}

function applyNodeRenumberingToEdges(edges: DisplayEdge[], renumberedNodes: Record<string, string>) {
  const remapped = edges.map((edge) => {
    const a = remapNodeId(edge.a, renumberedNodes);
    const b = remapNodeId(edge.b, renumberedNodes);
    const [start, end] = [a, b].sort();
    return {
      ...edge,
      id: `${start}::${end}`,
      a: start,
      b: end,
      edgeIds: edge.edgeIds.map((edgeId) => {
        const prefix = "edge_";
        if (!edgeId.startsWith(prefix)) return edgeId;
        const rawNodes = edgeId.slice(prefix.length).split("_");
        if (rawNodes.length < 4) return edgeId;
        const source = `${rawNodes[0]}_${rawNodes[1]}`;
        const target = `${rawNodes[2]}_${rawNodes[3]}`;
        return `edge_${remapNodeId(source, renumberedNodes)}_${remapNodeId(target, renumberedNodes)}`;
      }),
    };
  });

  const grouped = new Map<string, DisplayEdge>();
  remapped.forEach((edge) => {
    const existing = grouped.get(edge.id);
    if (existing) {
      existing.edgeIds.push(...edge.edgeIds);
      return;
    }
    grouped.set(edge.id, {
      ...edge,
      edgeIds: [...edge.edgeIds],
    });
  });
  return [...grouped.values()];
}

function upsertGraphNode(
  graph: BackendFloorGraph | null,
  point: Point,
  location: number,
  metersPerPixel?: number | null,
): BackendFloorGraph {
  return {
    frame: graph?.frame,
    meters_per_pixel: graph?.meters_per_pixel ?? metersPerPixel ?? undefined,
    nodes: {
      ...(graph?.nodes ?? {}),
      [point.id]: {
        id: point.id,
        location,
        type: "location",
        corridors: [],
        x: point.x,
        y: point.y,
      },
    },
    edges: graph?.edges ?? [],
  };
}


export function CreateFloor() {
  const navigate = useNavigate();
  const { floorId } = useParams();
  const { floors } = useAvailableFloors();
  const editingFloor = floorId ? getFloorById(floors, floorId) : undefined;
  const hydratedFloorIdRef = useRef<string | null>(null);
  const suppressNextMapClickRef = useRef(false);
  const lastPointInteractionAtRef = useRef(0);
  const availableBuildings = getBuildings(floors);
  const [isAdmin, setIsAdmin] = useState(false);
  const [step, setStep] = useState<CreationStep>("upload");
  const [buildingMode, setBuildingMode] = useState<"existing" | "new">(editingFloor ? "existing" : "new");
  const [buildingName, setBuildingName] = useState(editingFloor?.buildingName ?? "");
  const [floorName, setFloorName] = useState(editingFloor?.levelLabel ?? "");
  const [scaleMode, setScaleMode] = useState<"known" | "measure">("known");
  const [metersPerPixelInput, setMetersPerPixelInput] = useState(
    editingFloor?.metersPerPixel ? String(editingFloor.metersPerPixel) : "",
  );
  const [calibrationDistanceMeters, setCalibrationDistanceMeters] = useState("");
  const [calibrationPoints, setCalibrationPoints] = useState<CalibrationPoint[]>([]);
  const [floorImage, setFloorImage] = useState<string | null>(null);
  const [floorImageDimensions, setFloorImageDimensions] = useState<ImageDimensions | null>(null);
  const [floorImageFile, setFloorImageFile] = useState<File | null>(null);
  const [backendFloorId, setBackendFloorId] = useState<string | null>(editingFloor?.id ?? null);
  const [isCreatingFloor, setIsCreatingFloor] = useState(false);
  const [mappingMessage, setMappingMessage] = useState<string | null>(null);
  const [mappingError, setMappingError] = useState<string | null>(null);
  const [isSavingPoint, setIsSavingPoint] = useState(false);
  const [isSuggestingPoints, setIsSuggestingPoints] = useState(false);
  const [isSavingEdge, setIsSavingEdge] = useState(false);
  const [isSuggestingEdges, setIsSuggestingEdges] = useState(false);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState<string | null>(null);
  const [selectedPointId, setSelectedPointId] = useState<string | null>(null);
  const [activeCapturePointId, setActiveCapturePointId] = useState<string | null>(null);
  const [pointMarkerScale, setPointMarkerScale] = useState(0.8);
  const [points, setPoints] = useState<Point[]>(
    editingFloor?.nodes.map((node, index) => ({
      id: `P${index + 1}`,
      name: labelForPoint(index),
      x: node.x ?? 50,
      y: node.y ?? 50,
      images: {},
    })) ?? [],
  );
  const [edges, setEdges] = useState<DisplayEdge[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const activeFloorId = backendFloorId ?? floorId ?? null;
  const { graph, setGraph } = useFloorGraph(activeFloorId);
  const pointsForCapture = [...points].sort((a, b) => Number(isPointComplete(a)) - Number(isPointComplete(b)));
  const pointIdsKey = points.map((point) => point.id).join("|");
  const knownMetersPerPixel = Number.parseFloat(metersPerPixelInput);
  const calibrationDistanceValue = Number.parseFloat(calibrationDistanceMeters);
  const measuredMetersPerPixel =
    calibrationPoints.length === 2 &&
    floorImageDimensions &&
    Number.isFinite(calibrationDistanceValue) &&
    calibrationDistanceValue > 0
      ? calibrationDistanceValue /
        Math.hypot(
          calibrationPoints[1].x - calibrationPoints[0].x,
          calibrationPoints[1].y - calibrationPoints[0].y,
        )
      : null;
  const resolvedMetersPerPixel =
    scaleMode === "known"
      ? Number.isFinite(knownMetersPerPixel) && knownMetersPerPixel > 0
        ? knownMetersPerPixel
        : null
      : measuredMetersPerPixel;

  const stepIndex = steps.findIndex((item) => item.key === step);

  useEffect(() => {
    setIsAdmin(isAdminMode());
  }, []);

  useEffect(() => {
    if (!editingFloor || hydratedFloorIdRef.current === editingFloor.id) return;

    hydratedFloorIdRef.current = editingFloor.id;
    setBuildingMode("existing");
    setBuildingName(editingFloor.buildingName ?? "");
    setFloorName(editingFloor.levelLabel ?? "");
    setMetersPerPixelInput(
      editingFloor.metersPerPixel ? String(editingFloor.metersPerPixel) : "",
    );
    setBackendFloorId(editingFloor.id);
  }, [editingFloor]);

  useEffect(() => {
    if (!editingFloor && availableBuildings.length === 0) {
      setBuildingMode("new");
      return;
    }
    if (buildingMode === "existing" && !buildingName && availableBuildings[0]) {
      setBuildingName(availableBuildings[0]);
    }
  }, [availableBuildings, buildingMode, buildingName, editingFloor]);

  useEffect(() => {
    if (!graph) return;
    const nextPoints = Object.values(graph.nodes)
      .sort((a, b) => (a.location ?? 0) - (b.location ?? 0))
      .map((node, index) => ({
        id: node.id,
        name: labelForPoint(index),
        x: node.x ?? 50,
        y: node.y ?? 50,
        images: {},
      }));
    setPoints((current) => {
      const currentImages = new Map(current.map((point) => [point.id, point.images]));
      return nextPoints.map((point) => ({
        ...point,
        images: currentImages.get(point.id) ?? {},
      }));
    });
    setEdges(normalizeDisplayEdges(graph.edges ?? []));
  }, [graph]);

  useEffect(() => {
    if (!editingFloor?.imageUrl || floorImageFile) return;

    let cancelled = false;
    setFloorImage(editingFloor.imageUrl);
    const probe = new Image();
    probe.onload = () => {
      if (cancelled) return;
      setFloorImageDimensions({
        width: probe.naturalWidth,
        height: probe.naturalHeight,
      });
    };
    probe.src = editingFloor.imageUrl;

    return () => {
      cancelled = true;
    };
  }, [editingFloor?.imageUrl, floorImageFile]);

  useEffect(() => {
    if (!activeFloorId || points.length === 0) return;

    let cancelled = false;
    Promise.all(
      points.map(async (point) => {
        try {
          const session = await getNodeCaptureSession(activeFloorId, point.id);
          return {
            pointId: point.id,
            images: Object.fromEntries(
              session.captured_directions.map((direction) => [direction as CaptureDirection, `${direction} saved`]),
            ) as Partial<Record<CaptureDirection, string>>,
          };
        } catch {
          return { pointId: point.id, images: {} as Partial<Record<CaptureDirection, string>> };
        }
      }),
    ).then((results) => {
      if (cancelled) return;
      const byPoint = new Map(results.map((result) => [result.pointId, result.images]));
      setPoints((current) =>
        current.map((point) => ({
          ...point,
          images: {
            ...byPoint.get(point.id),
            ...point.images,
          },
        })),
      );
    });

    return () => {
      cancelled = true;
    };
  }, [activeFloorId, pointIdsKey]);

  useEffect(() => {
    if (step !== "add-images") return;

    setActiveCapturePointId((currentPointId) => {
      if (currentPointId && points.some((point) => point.id === currentPointId)) {
        return currentPointId;
      }

      const orderedPoints = [...points].sort((a, b) => Number(isPointComplete(a)) - Number(isPointComplete(b)));
      return orderedPoints.find((point) => !isPointComplete(point))?.id ?? orderedPoints[0]?.id ?? null;
    });
  }, [step, pointIdsKey, points]);

  const pointLookup = useMemo(
    () => new Map(points.map((point) => [point.id, point])),
    [points],
  );
  const selectedDisplayEdge = useMemo(
    () => edges.find((edge) => edge.id === selectedEdgeId) ?? null,
    [edges, selectedEdgeId],
  );

  const handleImageUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setFloorImageFile(file);
    setBackendFloorId(editingFloor?.id ?? floorId ?? null);
    setCalibrationPoints([]);
    setMappingMessage(null);
    setMappingError(null);
    const reader = new FileReader();
    reader.onload = (event) => {
      const nextImage = event.target?.result as string;
      setFloorImage(nextImage);
      const probe = new Image();
      probe.onload = () => {
        setFloorImageDimensions({
          width: probe.naturalWidth,
          height: probe.naturalHeight,
        });
      };
      probe.src = nextImage;
    };
    reader.readAsDataURL(file);
  };

  const createFloorAndExtractRooms = async () => {
    if (!editingFloor && !floorImageFile) return;

    const nextFloorId = activeFloorId ?? slugifyFloorId(`${buildingName}_${floorName}`);
    setIsCreatingFloor(true);
    setMappingError(null);
    setMappingMessage(editingFloor ? "Saving floor details..." : "Uploading floor map...");

    try {
      const created = editingFloor
        ? await updateFloor(nextFloorId, {
            name: `${buildingName.trim()} ${floorName.trim()}`.trim(),
            buildingName: buildingName.trim(),
            levelLabel: floorName.trim(),
            metersPerPixel: resolvedMetersPerPixel ?? undefined,
            floorplan: floorImageFile,
          })
        : await createFloor({
            floorId: nextFloorId,
            name: `${buildingName.trim()} ${floorName.trim()}`.trim(),
            buildingName: buildingName.trim(),
            levelLabel: floorName.trim(),
            metersPerPixel: resolvedMetersPerPixel ?? undefined,
            floorplan: floorImageFile!,
          });
      setBackendFloorId(created.floor_id);
      setStep("define-points");
      setMappingMessage(editingFloor ? null : "Floor map saved.");
      window.dispatchEvent(new Event("ogen_floors_changed"));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not create the floor map.";
      setMappingError(message);
      setMappingMessage(null);
    } finally {
      setIsCreatingFloor(false);
    }
  };

  const handleCalibrationMapClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!floorImageDimensions || scaleMode !== "measure") return;
    const rect = e.currentTarget.getBoundingClientRect();
    const imageFrame = getContainedImageFrame(
      rect.width,
      rect.height,
      floorImageDimensions.width,
      floorImageDimensions.height,
    );
    const relativeX = e.clientX - rect.left - imageFrame.left;
    const relativeY = e.clientY - rect.top - imageFrame.top;
    if (
      relativeX < 0 ||
      relativeY < 0 ||
      relativeX > imageFrame.width ||
      relativeY > imageFrame.height
    ) {
      return;
    }
    const x = (relativeX / imageFrame.width) * floorImageDimensions.width;
    const y = (relativeY / imageFrame.height) * floorImageDimensions.height;
    setCalibrationPoints((current) => (current.length >= 2 ? [{ x, y }] : [...current, { x, y }]));
  };

  const handleMapClick = async (e: React.MouseEvent<HTMLDivElement>) => {
    if (step !== "define-points") return;
    const recentlyInteractedWithPoint = Date.now() - lastPointInteractionAtRef.current < 1200;
    if (suppressNextMapClickRef.current || recentlyInteractedWithPoint) {
      suppressNextMapClickRef.current = false;
      return;
    }
    if (!activeFloorId) return;
    const imageDimensions = floorImageDimensions;
    if (!imageDimensions) return;

    const rect = e.currentTarget.getBoundingClientRect();
    const imageFrame = getContainedImageFrame(
      rect.width,
      rect.height,
      imageDimensions.width,
      imageDimensions.height,
    );
    const relativeX = e.clientX - rect.left - imageFrame.left;
    const relativeY = e.clientY - rect.top - imageFrame.top;

    if (
      relativeX < 0 ||
      relativeY < 0 ||
      relativeX > imageFrame.width ||
      relativeY > imageFrame.height
    ) {
      return;
    }

    const x = (relativeX / imageFrame.width) * 100;
    const y = (relativeY / imageFrame.height) * 100;
    setSelectedPointId(null);
    setIsSavingPoint(true);
    setMappingError(null);
    try {
      const created = await createFloorNode(activeFloorId, { x, y });
      const nextPoint = {
        id: created.node_id,
        name: labelForPoint(created.location - 1),
        x,
        y,
        images: {},
      };
      setPoints((current) => [...current, nextPoint]);
      setGraph((current) => upsertGraphNode(current, nextPoint, created.location, resolvedMetersPerPixel));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not save the guide point.";
      setMappingError(message);
    } finally {
      setIsSavingPoint(false);
    }
  };

  const movePoint = async (id: string, x: number, y: number, persist = false) => {
    const nextX = clamp(x, 0, 100);
    const nextY = clamp(y, 0, 100);
    setPoints((current) =>
      current.map((point) => (point.id === id ? { ...point, x: nextX, y: nextY } : point)),
    );
    setGraph((current) => {
      if (!current?.nodes[id]) return current;
      return {
        ...current,
        nodes: {
          ...current.nodes,
          [id]: {
            ...current.nodes[id],
            x: nextX,
            y: nextY,
          },
        },
      };
    });

    if (!persist || !activeFloorId) return;
    setIsSavingPoint(true);
    setMappingError(null);
    try {
      await updateFloorNode(activeFloorId, id, { x: nextX, y: nextY });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not move the guide point.";
      setMappingError(message);
    } finally {
      setIsSavingPoint(false);
    }
  };

  const removePoint = async (id: string) => {
    if (!activeFloorId) return;
    setIsSavingPoint(true);
    setMappingError(null);
    try {
      const result = await deleteFloorNode(activeFloorId, id);
      setPoints((current) =>
        applyNodeRenumberingToPoints(
          current.filter((point) => point.id !== id),
          result.renumbered_nodes,
        ),
      );
      setEdges((current) =>
        applyNodeRenumberingToEdges(
          current.filter((edge) => edge.a !== id && edge.b !== id),
          result.renumbered_nodes,
        ),
      );
      setGraph((current) =>
        current
          ? {
              ...current,
              nodes: Object.fromEntries(
                Object.entries(current.nodes)
                  .filter(([nodeId]) => nodeId !== id)
                  .map(([nodeId, node]) => {
                    const nextNodeId = remapNodeId(nodeId, result.renumbered_nodes);
                    const nextLocation = Number.parseInt(nextNodeId.replace("node_", ""), 10);
                    return [
                      nextNodeId,
                      {
                        ...node,
                        id: nextNodeId,
                        location: Number.isFinite(nextLocation) ? nextLocation : node.location,
                      },
                    ];
                  }),
              ),
              edges: current.edges
                .filter((edge) => edge.a !== id && edge.b !== id)
                .map((edge) => {
                  const a = remapNodeId(edge.a, result.renumbered_nodes);
                  const b = remapNodeId(edge.b, result.renumbered_nodes);
                  return {
                    ...edge,
                    id: `edge_${a}_${b}`,
                    a,
                    b,
                  };
                }),
            }
          : current,
      );
      setSelectedGraphNodeId((current) => (current ? remapNodeId(current, result.renumbered_nodes) : null));
      setSelectedPointId((current) => {
        if (!current || current === id) return null;
        return remapNodeId(current, result.renumbered_nodes);
      });
      setSelectedEdgeId((current) => {
        if (!current) return null;
        const [a, b] = current.split("::");
        if (!a || !b || a === id || b === id) return null;
        const nextA = remapNodeId(a, result.renumbered_nodes);
        const nextB = remapNodeId(b, result.renumbered_nodes);
        return [nextA, nextB].sort().join("::");
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not delete the guide point.";
      setMappingError(message);
    } finally {
      setIsSavingPoint(false);
    }
  };

  const suggestPoints = async () => {
    if (!activeFloorId || !floorImage) return;

    setIsSuggestingPoints(true);
    setMappingError(null);
    setMappingMessage("Suggesting guide points...");

    try {
      const result = await suggestFloorPoints(activeFloorId);
      const existingPositions = points.map((point) => ({ x: point.x, y: point.y }));
      const minimumDistance = 6;
      const acceptedSuggestions = result.points.filter((point) => {
        return !existingPositions.some((existing) => {
          return Math.hypot(existing.x - point.x, existing.y - point.y) < minimumDistance;
        });
      });

      if (acceptedSuggestions.length === 0) {
        setMappingMessage(
          result.warnings[0] ??
            "No new guide points were suggested. You can still add them manually by tapping the map.",
        );
        return;
      }

      const createdNodes: Array<{
        created: { node_id: string; location: number };
        point: Point;
      }> = [];
      for (const suggestion of acceptedSuggestions) {
        const created = await createFloorNode(activeFloorId, { x: suggestion.x, y: suggestion.y });
        createdNodes.push({
          created,
          point: {
            id: created.node_id,
            name: labelForPoint(created.location - 1),
            x: suggestion.x,
            y: suggestion.y,
            images: {},
          },
        });
      }

      setPoints((current) => renumberPoints([...current, ...createdNodes.map((entry) => entry.point)]));
      setGraph((current) => {
        let nextGraph = current;
        createdNodes.forEach((entry) => {
          nextGraph = upsertGraphNode(
            nextGraph,
            entry.point,
            entry.created.location,
            resolvedMetersPerPixel,
          );
        });
        return nextGraph;
      });
      setMappingMessage(
        `Suggested ${createdNodes.length} guide point${createdNodes.length === 1 ? "" : "s"}. Remove the bad ones and add anything missing.`,
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not suggest guide points.";
      setMappingError(message);
      setMappingMessage(null);
    } finally {
      setIsSuggestingPoints(false);
    }
  };

  const createConnection = async (
    aId: string,
    bId: string,
    options?: { currentEdges?: DisplayEdge[]; silent?: boolean },
  ) => {
    if (!activeFloorId || aId === bId) return null;
    const a = pointLookup.get(aId);
    const b = pointLookup.get(bId);
    if (!a || !b) return null;

    const activeEdges = options?.currentEdges ?? edges;
    const normalizedId = getNormalizedDisplayEdgeId(aId, bId);
    if (activeEdges.some((edge) => edge.id === normalizedId)) {
      return null;
    }

    const connectionCounts = countConnectionsByNode(activeEdges);
    if ((connectionCounts.get(aId) ?? 0) >= 4 || (connectionCounts.get(bId) ?? 0) >= 4) {
      if (!options?.silent) {
        setMappingError("Each point can have at most 4 total connections.");
      }
      return null;
    }

    setIsSavingEdge(true);
    setMappingError(null);
    try {
      const directionCode = getEdgeDirectionCode(a, b);
      const pixelDistance = Math.hypot(b.x - a.x, b.y - a.y);
      const lengthM = resolvedMetersPerPixel ? pixelDistance * resolvedMetersPerPixel : pixelDistance;
      const createdEdges = await createFloorEdge(activeFloorId, {
        a: aId,
        b: bId,
        directionCode,
        lengthM,
        bidirectional: true,
      });
      const normalizedCreatedEdges = normalizeDisplayEdges(createdEdges);
      setEdges((current) => [...current, ...normalizedCreatedEdges]);
      setGraph((current) =>
        current
          ? {
              ...current,
              edges: [...current.edges, ...createdEdges],
            }
          : current,
      );
      return normalizedCreatedEdges;
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not save the connection.";
      setMappingError(message);
      return null;
    } finally {
      setIsSavingEdge(false);
    }
  };

  const removeConnection = async (edge: DisplayEdge) => {
    if (!activeFloorId) return;
    setIsSavingEdge(true);
    setMappingError(null);
    try {
      await Promise.all(edge.edgeIds.map((edgeId) => deleteFloorEdge(activeFloorId, edgeId)));
      setEdges((current) => current.filter((item) => item.id !== edge.id));
      setGraph((current) =>
        current
          ? {
              ...current,
              edges: current.edges.filter((item) => !edge.edgeIds.includes(item.id)),
            }
          : current,
      );
      setSelectedEdgeId((current) => (current === edge.id ? null : current));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not remove the connection.";
      setMappingError(message);
    } finally {
      setIsSavingEdge(false);
    }
  };

  const handleGraphNodeSelect = async (nodeId: string) => {
    if (selectedGraphNodeId === nodeId) {
      setSelectedGraphNodeId(null);
      return;
    }
    if (!selectedGraphNodeId) {
      setSelectedGraphNodeId(nodeId);
      return;
    }
    const firstNodeId = selectedGraphNodeId;
    setSelectedGraphNodeId(null);
    await createConnection(firstNodeId, nodeId);
  };

  const suggestConnections = async () => {
    if (!floorImage || points.length < 2) return;

    setIsSuggestingEdges(true);
    setMappingError(null);
    try {
      const image = await loadImageElement(floorImage);
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      if (!context) {
        throw new Error("Could not analyze the floor image.");
      }
      context.drawImage(image, 0, 0);
      const imageData = context.getImageData(0, 0, canvas.width, canvas.height);
      const diagonal = Math.hypot(canvas.width, canvas.height);
      const dominantAxisAngle = estimateDominantCorridorAngle(points, canvas.width, canvas.height);
      const maxDistance = diagonal * 0.24;
      const nearSegmentThreshold = diagonal * 0.024;
      const axisAlignmentThreshold = 0.82;
      const suggestions: Array<{ a: string; b: string; score: number }> = [];
      const existingEdgeIds = new Set(edges.map((edge) => edge.id));

      for (const point of points) {
        const pointPosition = getPointPixelCoordinates(point, canvas.width, canvas.height);
        const bestCandidateByDirection = new Map<string, { a: string; b: string; score: number }>();

        for (const candidate of points) {
          if (candidate.id === point.id) continue;

          const key = getNormalizedDisplayEdgeId(point.id, candidate.id);
          if (existingEdgeIds.has(key)) continue;

          const candidatePosition = getPointPixelCoordinates(candidate, canvas.width, canvas.height);
          const dx = candidatePosition.x - pointPosition.x;
          const dy = candidatePosition.y - pointPosition.y;
          const distance = Math.hypot(dx, dy);
          if (distance === 0 || distance > maxDistance) continue;

          const projected = getAxisProjectionScore(dx, dy, dominantAxisAngle);
          const axisAlignment = projected.alignment;
          if (axisAlignment < axisAlignmentThreshold) continue;

          const directionBucket = projected.axis === "primary"
            ? projected.axisComponent >= 0 ? "forward" : "backward"
            : projected.axisComponent >= 0 ? "clockwise" : "counterclockwise";
          const wallRatio = estimateWallCrossingRatio(imageData, pointPosition, candidatePosition);
          const distanceRatio = distance / maxDistance;
          const diagonalPenalty = 1 - axisAlignment;
          const corridorOffsetRatio = Math.abs(projected.crossComponent) / Math.max(distance, 1);

          const nearbyPointPenalty = points.reduce((count, otherPoint) => {
            if (otherPoint.id === point.id || otherPoint.id === candidate.id) {
              return count;
            }
            const otherPosition = getPointPixelCoordinates(otherPoint, canvas.width, canvas.height);
            const distanceToSegment = distancePointToSegment(otherPosition, pointPosition, candidatePosition);
            return distanceToSegment < nearSegmentThreshold ? count + 1 : count;
          }, 0);

          const score =
            wallRatio * 5 +
            distanceRatio * 1.15 +
            diagonalPenalty * 4.5 +
            corridorOffsetRatio * 2.5 +
            nearbyPointPenalty * 0.28;

          if (wallRatio > 0.16) continue;

          const existing = bestCandidateByDirection.get(directionBucket);
          if (!existing || score < existing.score) {
            bestCandidateByDirection.set(directionBucket, {
              a: point.id,
              b: candidate.id,
              score,
            });
          }
        }

        bestCandidateByDirection.forEach((suggestion) => {
          const normalizedId = getNormalizedDisplayEdgeId(suggestion.a, suggestion.b);
          if (suggestions.some((item) => getNormalizedDisplayEdgeId(item.a, item.b) === normalizedId)) {
            return;
          }
          suggestions.push(suggestion);
        });
      }

      suggestions.sort((left, right) => left.score - right.score);

      const simulatedEdges = [...edges];
      let createdCount = 0;
      for (const suggestion of suggestions) {
        const createdEdges = await createConnection(suggestion.a, suggestion.b, {
          currentEdges: simulatedEdges,
          silent: true,
        });
        if (!createdEdges?.length) continue;
        simulatedEdges.push(...createdEdges);
        createdCount += createdEdges.length;
      }
      setMappingMessage(
        createdCount
          ? `Suggested ${createdCount} walkable connections. Tap a line to remove it or tap two points to add one.`
          : "No obvious connections were suggested. You can still connect points manually.",
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not suggest graph connections.";
      setMappingError(message);
    } finally {
      setIsSuggestingEdges(false);
    }
  };

  const markCaptured = (
    pointId: string,
    direction: CaptureDirection,
    file: File | undefined,
  ) => {
    if (!file) return;
    setPoints((current) =>
      current.map((point) =>
        point.id === pointId
          ? { ...point, images: { ...point.images, [direction]: file.name } }
          : point,
      ),
    );
  };

  if (!isAdmin) {
    return (
      <div className="min-h-screen bg-background pb-20">
        <HamburgerMenu selectedFloorId={floorId} />
        <div className="max-w-screen-sm mx-auto">
          <header className="px-16 py-4 flex items-center border-b border-border bg-card sticky top-0 z-10">
            <button
              onClick={() => navigate(-1)}
              className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
              aria-label="Back"
            >
              <ChevronLeft className="w-6 h-6" />
            </button>
            <h1 className="flex-1 text-xl font-semibold text-center">Floor Setup</h1>
            <div className="w-10" />
          </header>

          <div className="p-6">
            <div className="bg-card border border-border rounded-3xl p-8 text-center shadow-sm">
              <div className="w-20 h-20 bg-accent rounded-full flex items-center justify-center mx-auto mb-5">
                <Shield className="w-10 h-10 text-primary" />
              </div>
              <h2 className="text-2xl font-bold mb-3">Admin mode is off</h2>
              <p className="text-muted-foreground mb-6">
                Turn on admin mode in Settings to add or edit floors.
              </p>
              <button
                onClick={() => navigate("/settings")}
                className="w-full bg-primary text-primary-foreground rounded-2xl p-5 font-semibold shadow-lg hover:shadow-xl transition-all"
              >
                Open Settings
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background pb-20">
      <HamburgerMenu selectedFloorId={floorId} />
      <div className="max-w-screen-sm mx-auto">
        <header className="px-16 py-4 flex items-center border-b border-border bg-card sticky top-0 z-10">
          <button
            onClick={() => navigate(-1)}
            className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
            aria-label="Back"
          >
            <ChevronLeft className="w-6 h-6" />
          </button>
          <h1 className="flex-1 text-xl font-semibold text-center">{editingFloor ? "Edit Floor" : "Add a Floor"}</h1>
          <div className="w-10" />
        </header>

        <div className="px-4 py-4 bg-card border-b border-border">
          <div className="flex items-center justify-between mb-2">
            {steps.map((item, index) => {
              const isActive = index <= stepIndex;
              const isCurrent = index === stepIndex;

              return (
                <div key={item.key} className="flex items-center flex-1">
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center transition-colors ${
                    isActive ? "bg-emerald-100 text-emerald-700" : "bg-muted text-muted-foreground"
                  } ${isCurrent ? "ring-4 ring-emerald-200" : ""}`}>
                    {isActive ? <CheckCircle2 className="w-5 h-5" /> : index + 1}
                  </div>
                  {index < steps.length - 1 ? (
                    <div className={`flex-1 h-1 mx-2 rounded-full transition-colors ${
                      index < stepIndex ? "bg-emerald-400" : "bg-muted"
                    }`} />
                  ) : null}
                </div>
              );
            })}
          </div>
          <p className="text-center text-sm text-muted-foreground">{steps[stepIndex].label}</p>
        </div>

        <div className="p-4">
          <AnimatePresence mode="wait">
            {step === "upload" ? (
              <motion.div
                key="upload"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-6"
              >
                <div className="space-y-3">
                  <label className="block text-sm font-semibold">Building</label>
                  {!editingFloor ? (
                    <div className="grid grid-cols-2 gap-3">
                      <button
                        type="button"
                        onClick={() => {
                          setBuildingMode("existing");
                          if (!buildingName && availableBuildings[0]) {
                            setBuildingName(availableBuildings[0]);
                          }
                        }}
                        disabled={availableBuildings.length === 0}
                        className={`rounded-xl border px-4 py-3 text-sm font-semibold transition-all ${
                          buildingMode === "existing"
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-card text-foreground"
                        } disabled:cursor-not-allowed disabled:opacity-50`}
                      >
                        Use existing
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setBuildingMode("new");
                          if (availableBuildings.includes(buildingName)) {
                            setBuildingName("");
                          }
                        }}
                        className={`rounded-xl border px-4 py-3 text-sm font-semibold transition-all ${
                          buildingMode === "new"
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-card text-foreground"
                        }`}
                      >
                        Create new
                      </button>
                    </div>
                  ) : null}

                  {buildingMode === "existing" && availableBuildings.length > 0 ? (
                    <select
                      value={buildingName}
                      onChange={(e) => setBuildingName(e.target.value)}
                      className="w-full px-4 py-3 bg-card border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                    >
                      {availableBuildings.map((building) => (
                        <option key={building} value={building}>
                          {building}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      value={buildingName}
                      onChange={(e) => setBuildingName(e.target.value)}
                      placeholder="e.g., Health & Wellness Facility"
                      className="w-full px-4 py-3 bg-card border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                    />
                  )}

                  {!editingFloor && buildingMode === "existing" && availableBuildings.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      No buildings yet. Create the first one here.
                    </p>
                  ) : null}
                </div>

                <div>
                  <label className="block text-sm font-semibold mb-2">Floor</label>
                  <input
                    type="text"
                    value={floorName}
                    onChange={(e) => setFloorName(e.target.value)}
                    placeholder="e.g., Ground floor"
                    className="w-full px-4 py-3 bg-card border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                  />
                </div>

                <div className="space-y-3 rounded-xl border border-border bg-card p-4">
                  <div>
                    <p className="text-sm font-semibold text-foreground">Map Scale (Optional)</p>
                    <p className="text-sm text-muted-foreground">
                      Save a meters-to-pixel ratio so located positions can be placed away from the anchor point.
                    </p>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <button
                      type="button"
                      onClick={() => setScaleMode("known")}
                      className={`rounded-xl border px-4 py-3 text-sm font-semibold transition-all ${
                        scaleMode === "known"
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background text-foreground"
                      }`}
                    >
                      Enter ratio
                    </button>
                    <button
                      type="button"
                      onClick={() => setScaleMode("measure")}
                      className={`rounded-xl border px-4 py-3 text-sm font-semibold transition-all ${
                        scaleMode === "measure"
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background text-foreground"
                      }`}
                    >
                      Measure on map
                    </button>
                  </div>

                  {scaleMode === "known" ? (
                    <div>
                      <label className="block text-sm font-semibold mb-2">Meters per pixel</label>
                      <input
                        type="number"
                        min="0"
                        step="any"
                        value={metersPerPixelInput}
                        onChange={(e) => setMetersPerPixelInput(e.target.value)}
                        placeholder="e.g., 0.02"
                        className="w-full px-4 py-3 bg-background border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                      />
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div>
                        <label className="block text-sm font-semibold mb-2">Real distance between the two marks</label>
                        <input
                          type="number"
                          min="0"
                          step="any"
                          value={calibrationDistanceMeters}
                          onChange={(e) => setCalibrationDistanceMeters(e.target.value)}
                          placeholder="e.g., 5"
                          className="w-full px-4 py-3 bg-background border border-border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                        />
                      </div>
                      <p className="text-sm text-muted-foreground">
                        Tap two points on the floor map below, then enter the real-world distance in meters.
                      </p>
                      {measuredMetersPerPixel ? (
                        <p className="text-sm font-semibold text-foreground">
                          Calculated ratio: {measuredMetersPerPixel.toFixed(6)} meters per pixel
                        </p>
                      ) : null}
                    </div>
                  )}
                </div>

                <div>
                  <label className="block text-sm font-semibold mb-2">Floor Map</label>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/*"
                    onChange={handleImageUpload}
                    className="hidden"
                  />

                  {!floorImage ? (
                    <button
                      onClick={() => fileInputRef.current?.click()}
                      className="w-full aspect-video bg-card border-2 border-dashed border-border rounded-2xl flex flex-col items-center justify-center gap-3 hover:border-primary hover:bg-accent transition-all"
                    >
                      <Upload className="w-12 h-12 text-muted-foreground" />
                      <span className="text-muted-foreground">Upload a map image</span>
                    </button>
                  ) : (
                    <div
                      className={`relative ${scaleMode === "measure" ? "cursor-crosshair" : ""}`}
                      onClick={handleCalibrationMapClick}
                    >
                      <img src={floorImage} alt="Floor map" className="w-full aspect-video object-contain rounded-2xl border border-border bg-background" />
                      {scaleMode === "measure" && floorImageDimensions ? (
                        <svg
                          className="absolute inset-0 h-full w-full"
                          viewBox={`0 0 ${floorImageDimensions.width} ${floorImageDimensions.height}`}
                          preserveAspectRatio="xMidYMid meet"
                        >
                          {calibrationPoints.length === 2 ? (
                            <line
                              x1={calibrationPoints[0].x}
                              y1={calibrationPoints[0].y}
                              x2={calibrationPoints[1].x}
                              y2={calibrationPoints[1].y}
                              stroke="#10b981"
                              strokeWidth="6"
                              strokeLinecap="round"
                            />
                          ) : null}
                          {calibrationPoints.map((point, index) => (
                            <g key={`${point.x}-${point.y}-${index}`} transform={`translate(${point.x} ${point.y})`}>
                              <circle r="14" fill="rgba(16, 185, 129, 0.2)" />
                              <circle r="8" fill="#10b981" stroke="#ffffff" strokeWidth="2" />
                            </g>
                          ))}
                        </svg>
                      ) : null}
                      <button
                        onClick={() => {
                          const existingImageUrl = editingFloor?.imageUrl ?? null;
                          setFloorImage(existingImageUrl);
                          setFloorImageFile(null);
                          setCalibrationPoints([]);
                          if (!existingImageUrl) {
                            setFloorImageDimensions(null);
                          }
                        }}
                        className="absolute top-2 right-2 p-2 bg-card rounded-full shadow-lg hover:bg-accent transition-colors"
                        aria-label="Remove floor map"
                      >
                        <Trash2 className="w-5 h-5 text-primary" />
                      </button>
                    </div>
                  )}
                </div>

                {mappingMessage && !isSuggestingPoints ? (
                  <div className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
                    {mappingMessage}
                  </div>
                ) : null}
                {mappingError ? (
                  <div className="rounded-xl border border-primary/40 bg-primary/10 p-3 text-sm text-foreground">
                    {mappingError}
                  </div>
                ) : null}

                <button
                  onClick={createFloorAndExtractRooms}
                  disabled={isCreatingFloor || !buildingName.trim() || !floorName.trim() || (!floorImage && !editingFloor)}
                  className="w-full bg-primary text-primary-foreground rounded-2xl p-5 disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-xl transition-all"
                >
                  <span className="text-lg font-semibold">
                    {isCreatingFloor ? "Preparing map..." : "Continue"}
                  </span>
                </button>
              </motion.div>
            ) : null}

            {step === "define-points" ? (
              <motion.div
                key="define-points"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-6"
              >
                <div className="bg-accent border border-border rounded-xl p-4">
                  <p className="text-sm text-foreground">
                    <strong>Tap the map</strong> at useful guide points, like entrances, turns, or landmarks.
                  </p>
                </div>

                <div className="rounded-xl border border-border bg-card p-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <p className="text-sm font-semibold text-foreground">Point size</p>
                      <p className="text-sm text-muted-foreground">Adjust the marker size while placing points.</p>
                    </div>
                    <span className="text-sm font-semibold text-foreground">{Math.round(pointMarkerScale * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min="55"
                    max="110"
                    step="5"
                    value={Math.round(pointMarkerScale * 100)}
                    onChange={(event) => setPointMarkerScale(Number(event.target.value) / 100)}
                    className="mt-3 w-full accent-primary"
                    aria-label="Point marker size"
                  />
                </div>

                {isSavingPoint || isSuggestingPoints ? (
                  <div className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
                    {isSuggestingPoints ? "Suggesting guide points..." : "Saving guide points..."}
                  </div>
                ) : null}
                {mappingMessage && !isSuggestingPoints && !isSavingPoint ? (
                  <div className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
                    {mappingMessage}
                  </div>
                ) : null}
                {mappingError ? (
                  <div className="rounded-xl border border-primary/40 bg-primary/10 p-3 text-sm text-foreground">
                    {mappingError}
                  </div>
                ) : null}

                <div
                  onClick={handleMapClick}
                  className="mobile-edit-canvas relative w-full aspect-video bg-card border-2 border-border rounded-2xl overflow-hidden cursor-crosshair"
                >
                  {floorImage ? (
                    <img src={floorImage} alt="Floor map" className="w-full h-full object-contain opacity-65" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-background text-sm text-muted-foreground">
                      Map preview
                    </div>
                  )}

                  <GuidePointOverlay
                    points={points}
                    imageWidth={floorImageDimensions?.width}
                    imageHeight={floorImageDimensions?.height}
                    interactive
                    markerScaleMultiplier={pointMarkerScale}
                    selectedPointId={selectedPointId}
                    onSelectPoint={setSelectedPointId}
                    onMovePoint={movePoint}
                    onDeletePoint={removePoint}
                    onBeginPointInteraction={() => {
                      lastPointInteractionAtRef.current = Date.now();
                      suppressNextMapClickRef.current = true;
                      window.setTimeout(() => {
                        suppressNextMapClickRef.current = false;
                      }, 1200);
                    }}
                  />
                </div>

                <button
                  onClick={suggestPoints}
                  disabled={!activeFloorId || !floorImage || isSavingPoint || isSuggestingPoints}
                  className="w-full rounded-2xl border-2 border-border bg-card p-4 text-sm font-semibold text-foreground transition-all hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Suggest points
                </button>

                <div className="flex gap-3">
                  <button
                    onClick={() => setStep("upload")}
                    className="flex-1 bg-card border-2 border-border text-foreground rounded-2xl p-5 hover:bg-accent transition-all"
                  >
                    <span className="text-lg font-semibold">Back</span>
                  </button>
                  <button
                    onClick={() => setStep("define-graph")}
                    disabled={points.length === 0}
                    className="flex-1 bg-primary text-primary-foreground rounded-2xl p-5 disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-xl transition-all"
                  >
                    <span className="text-lg font-semibold">Continue</span>
                  </button>
                </div>
              </motion.div>
            ) : null}

            {step === "define-graph" ? (
              <motion.div
                key="define-graph"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-6"
              >
                <div className="rounded-xl border border-border bg-card p-4">
                  <p className="text-sm text-muted-foreground">
                    Build the walkable graph between guide points. We can suggest connections, then you can tap a line to remove it or tap two points to add a missing one.
                  </p>
                </div>

                <div className="rounded-xl border border-border bg-card p-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <p className="text-sm font-semibold text-foreground">Point size</p>
                      <p className="text-sm text-muted-foreground">Shrink or enlarge the markers while editing the graph.</p>
                    </div>
                    <span className="text-sm font-semibold text-foreground">{Math.round(pointMarkerScale * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min="55"
                    max="110"
                    step="5"
                    value={Math.round(pointMarkerScale * 100)}
                    onChange={(event) => setPointMarkerScale(Number(event.target.value) / 100)}
                    className="mt-3 w-full accent-primary"
                    aria-label="Graph point marker size"
                  />
                </div>

                {isSavingEdge || isSuggestingEdges ? (
                  <div className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
                    {isSuggestingEdges ? "Suggesting walkable connections..." : "Saving graph changes..."}
                  </div>
                ) : null}
                {mappingMessage ? (
                  <div className="rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
                    {mappingMessage}
                  </div>
                ) : null}
                {mappingError ? (
                  <div className="rounded-xl border border-primary/40 bg-primary/10 p-3 text-sm text-foreground">
                    {mappingError}
                  </div>
                ) : null}

                <div className="flex gap-3">
                  <button
                    onClick={suggestConnections}
                    disabled={points.length < 2 || isSavingEdge || isSuggestingEdges}
                    className="flex-1 rounded-2xl border-2 border-border bg-card p-4 text-sm font-semibold text-foreground transition-all hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Suggest connections
                  </button>
                  <button
                    onClick={() => {
                      setSelectedGraphNodeId(null);
                      setSelectedEdgeId(null);
                    }}
                    className="flex-1 rounded-2xl border-2 border-border bg-card p-4 text-sm font-semibold text-foreground transition-all hover:bg-accent"
                  >
                    Clear selection
                  </button>
                </div>

                <div className="mobile-edit-canvas relative w-full aspect-video overflow-hidden rounded-2xl border-2 border-border bg-card">
                  {floorImage ? (
                    <img src={floorImage} alt="Floor graph map" className="h-full w-full object-contain opacity-65" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-background text-sm text-muted-foreground">
                      Map preview
                    </div>
                  )}

                  <GraphEdgeOverlay
                    edges={edges}
                    pointLookup={pointLookup}
                    imageWidth={floorImageDimensions?.width}
                    imageHeight={floorImageDimensions?.height}
                    selectedEdgeId={selectedEdgeId}
                    onSelectEdge={setSelectedEdgeId}
                  />

                  <GuidePointOverlay
                    points={points}
                    imageWidth={floorImageDimensions?.width}
                    imageHeight={floorImageDimensions?.height}
                    interactive
                    markerScaleMultiplier={pointMarkerScale}
                    selectedPointId={selectedGraphNodeId}
                    onSelectPoint={handleGraphNodeSelect}
                  />

                  {selectedDisplayEdge ? (
                    <button
                      type="button"
                      onClick={() => removeConnection(selectedDisplayEdge)}
                      className="absolute bottom-3 right-3 flex items-center gap-2 rounded-xl bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground shadow-lg transition-all hover:shadow-xl"
                      aria-label="Delete selected connection"
                    >
                      <Trash2 className="h-4 w-4" />
                      Delete edge
                    </button>
                  ) : null}
                </div>

                <div className="rounded-xl border border-border bg-card p-4">
                  <p className="text-sm text-muted-foreground">
                    {selectedGraphNodeId
                      ? `Selected ${pointLookup.get(selectedGraphNodeId)?.name ?? "point"}. Tap another point to connect them.`
                      : selectedEdgeId
                        ? "Connection selected. Tap the Delete edge button on the map or remove it below."
                        : "Tap two points to add a connection manually."}
                  </p>
                </div>

                {edges.length > 0 ? (
                  <div className="space-y-2">
                    <h3 className="text-sm font-semibold">Connections</h3>
                    <div className="max-h-72 space-y-2 overflow-y-auto rounded-2xl border border-border bg-card p-2">
                      {edges.map((edge) => {
                        const a = pointLookup.get(edge.a);
                        const b = pointLookup.get(edge.b);
                        const selected = edge.id === selectedEdgeId;
                        return (
                          <div
                            key={edge.id}
                            className={`flex items-center justify-between rounded-xl border p-3 ${
                              selected ? "border-primary bg-accent" : "border-border bg-card"
                            }`}
                          >
                            <button
                              type="button"
                              onClick={() => setSelectedEdgeId(edge.id)}
                              className="flex-1 text-left"
                            >
                              <span className="font-medium">
                                {a?.name ?? labelForNodeId(edge.a)} to {b?.name ?? labelForNodeId(edge.b)}
                              </span>
                              <span className="block text-sm text-muted-foreground">
                                {resolvedMetersPerPixel
                                  ? `${edge.len.toFixed(1)} m`
                                  : `${edge.len.toFixed(1)} px`} via {edge.dir}
                              </span>
                            </button>
                            <button
                              onClick={() => removeConnection(edge)}
                              className="rounded-lg p-1 transition-colors hover:bg-background"
                              aria-label={`Delete connection between ${a?.name ?? labelForNodeId(edge.a)} and ${b?.name ?? labelForNodeId(edge.b)}`}
                            >
                              <Trash2 className="h-4 w-4 text-primary" />
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-border bg-card p-4 text-sm text-muted-foreground">
                    No connections yet. Start with suggestions, then tidy them up.
                  </div>
                )}

                <div className="flex gap-3">
                  <button
                    onClick={() => setStep("define-points")}
                    className="flex-1 bg-card border-2 border-border text-foreground rounded-2xl p-5 hover:bg-accent transition-all"
                  >
                    <span className="text-lg font-semibold">Back</span>
                  </button>
                  <button
                    onClick={() => setStep("add-images")}
                    disabled={points.length === 0}
                    className="flex-1 bg-primary text-primary-foreground rounded-2xl p-5 disabled:opacity-50 disabled:cursor-not-allowed shadow-lg hover:shadow-xl transition-all"
                  >
                    <span className="text-lg font-semibold">Continue</span>
                  </button>
                </div>
              </motion.div>
            ) : null}

            {step === "add-images" ? (
              <motion.div
                key="add-images"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-6"
              >
                <div className="rounded-xl border border-border bg-card p-4">
                  <p className="text-sm text-muted-foreground">
                    Capture the view in each direction while standing at the matching point.
                  </p>
                  {activeCapturePointId ? (
                    <p className="mt-2 text-sm font-semibold text-primary">
                      Working on {pointLookup.get(activeCapturePointId)?.name ?? labelForNodeId(activeCapturePointId)}
                    </p>
                  ) : null}
                </div>

                <div className="relative w-full aspect-video bg-card border-2 border-border rounded-2xl overflow-hidden">
                  {floorImage ? (
                    <img src={floorImage} alt="Floor map with guide points" className="w-full h-full object-contain opacity-60" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-background text-sm text-muted-foreground">
                      Map preview
                    </div>
                  )}

                  <GuidePointOverlay
                    points={pointsForCapture}
                    imageWidth={floorImageDimensions?.width}
                    imageHeight={floorImageDimensions?.height}
                    showCompletion
                    selectedPointId={activeCapturePointId}
                  />
                </div>

                <div className="space-y-4">
                  <div className="max-h-[28rem] space-y-4 overflow-y-auto rounded-2xl border border-border bg-card p-2">
                    {pointsForCapture.map((point) => {
                      const complete = isPointComplete(point);
                      const active = point.id === activeCapturePointId;
                      return (
                      <div
                        key={point.id}
                        onPointerDownCapture={() => setActiveCapturePointId(point.id)}
                        onFocusCapture={() => setActiveCapturePointId(point.id)}
                        className={`p-4 border rounded-xl transition-all ${
                          active
                            ? "bg-primary/10 border-primary shadow-sm ring-2 ring-primary/20"
                            : complete
                            ? "bg-emerald-50 border-emerald-200"
                            : "bg-card border-border"
                        }`}
                      >
                        <div className="mb-3 flex items-center justify-between gap-3">
                          <h3 className="font-semibold">
                            {point.name}
                            {active ? <span className="ml-2 text-xs font-semibold text-primary">On map</span> : null}
                          </h3>
                          {complete ? (
                            <span className="rounded-full bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white">
                              Complete
                            </span>
                          ) : (
                            <span className="text-xs font-medium text-muted-foreground">
                              {Object.keys(point.images).length}/4 saved
                            </span>
                          )}
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          {directions.map((direction) => (
                            <label
                              key={direction}
                              onPointerDown={() => setActiveCapturePointId(point.id)}
                              onFocus={() => setActiveCapturePointId(point.id)}
                              className={`p-3 border border-dashed rounded-lg transition-all flex items-center justify-center gap-2 ${
                                point.images[direction]
                                  ? "border-emerald-300 bg-emerald-50 text-emerald-700"
                                  : "border-border hover:border-primary hover:bg-accent text-foreground"
                              }`}
                            >
                              <Camera className="w-4 h-4" />
                              <span className="text-sm capitalize">
                                {point.images[direction] ? `${direction} saved` : direction}
                              </span>
                              <input
                                type="file"
                                accept="image/*"
                                capture="environment"
                                className="hidden"
                                onChange={(event) => {
                                  setActiveCapturePointId(point.id);
                                  markCaptured(point.id, direction, event.target.files?.[0]);
                                }}
                              />
                            </label>
                          ))}
                        </div>
                      </div>
                      );
                    })}
                  </div>
                </div>

                <div className="flex gap-3">
                  <button
                    onClick={() => setStep("define-graph")}
                    className="flex-1 bg-card border-2 border-border text-foreground rounded-2xl p-5 hover:bg-accent transition-all"
                  >
                    <span className="text-lg font-semibold">Back</span>
                  </button>
                  <button
                    onClick={() => setStep("complete")}
                    className="flex-1 bg-primary text-primary-foreground rounded-2xl p-5 shadow-lg hover:shadow-xl transition-all"
                  >
                    <span className="text-lg font-semibold">Finish</span>
                  </button>
                </div>
              </motion.div>
            ) : null}

            {step === "complete" ? (
              <motion.div
                key="complete"
                initial={{ opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                className="py-12 text-center space-y-6"
              >
                <div className="w-24 h-24 rounded-full border border-emerald-200 bg-emerald-50 flex items-center justify-center mx-auto">
                  <CheckCircle2 className="w-14 h-14 text-emerald-600" />
                </div>
                <div>
                  <h2 className="text-2xl font-bold mb-2">{editingFloor ? "Floor Updated" : "Floor Added"}</h2>
                  <p className="text-muted-foreground">
                    {buildingName}, {floorName} is ready to review.
                  </p>
                </div>
                <button
                  onClick={() => {
                    if (activeFloorId) {
                      setSelectedFloorId(activeFloorId);
                    }
                    navigate("/");
                  }}
                  className="w-full bg-primary text-primary-foreground rounded-2xl p-5 shadow-lg hover:shadow-xl transition-all"
                >
                  <span className="text-lg font-semibold">Back to Places</span>
                </button>
              </motion.div>
            ) : null}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}

function RoomOverlay({
  imageWidth,
  imageHeight,
  rooms,
  selectedRoomId,
  onSelectRoom,
  readOnly = false,
}: {
  imageWidth: number;
  imageHeight: number;
  rooms: ExtractedRoom[];
  selectedRoomId: string | null;
  onSelectRoom: (roomId: string) => void;
  readOnly?: boolean;
}) {
  if (!imageWidth || !imageHeight || rooms.length === 0) return null;

  return (
    <svg
      className={`absolute inset-0 h-full w-full ${readOnly ? "pointer-events-none" : "pointer-events-auto"}`}
      viewBox={`0 0 ${imageWidth} ${imageHeight}`}
      preserveAspectRatio="xMidYMid meet"
      aria-label="Detected rooms"
    >
      <defs>
        <filter id="room-lift-shadow" x="-10%" y="-10%" width="120%" height="120%">
          <feDropShadow dx="0" dy="3" stdDeviation="3" floodColor="#0f172a" floodOpacity="0.22" />
        </filter>
      </defs>
      {rooms.map((room) => {
        const selected = room.id === selectedRoomId;
        const points = room.polygon.map((point) => `${point.x},${point.y}`).join(" ");
        const labelPoint = room.polygon[0] ?? { x: 0, y: 0 };

        return (
          <g key={room.id}>
            <polygon
              points={points}
              role={readOnly ? undefined : "button"}
              tabIndex={readOnly ? undefined : 0}
              aria-label={`${room.label} ${room.type}`}
              onClick={(event) => {
                if (readOnly) return;
                event.stopPropagation();
                onSelectRoom(room.id);
              }}
              onKeyDown={(event) => {
                if (readOnly) return;
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelectRoom(room.id);
                }
              }}
              className="transition-all"
              fill={selected ? "rgba(37, 99, 235, 0.30)" : "rgba(37, 99, 235, 0.12)"}
              stroke={selected ? "#1d4ed8" : "#2563eb"}
              strokeWidth={selected ? 3 : 1.6}
              filter={selected ? "url(#room-lift-shadow)" : undefined}
              style={{ cursor: readOnly ? "default" : "pointer" }}
            />
            {selected ? (
              <text
                x={labelPoint.x}
                y={labelPoint.y}
                dx="8"
                dy="18"
                fill="#0f172a"
                fontSize="18"
                fontWeight="700"
                paintOrder="stroke"
                stroke="white"
                strokeWidth="4"
              >
                {room.label}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

function GuidePointOverlay({
  points,
  imageWidth,
  imageHeight,
  showCompletion = false,
  interactive = false,
  markerScaleMultiplier = 1,
  selectedPointId = null,
  onSelectPoint,
  onMovePoint,
  onDeletePoint,
  onBeginPointInteraction,
}: {
  points: Point[];
  imageWidth?: number;
  imageHeight?: number;
  showCompletion?: boolean;
  interactive?: boolean;
  markerScaleMultiplier?: number;
  selectedPointId?: string | null;
  onSelectPoint?: (pointId: string) => void;
  onMovePoint?: (pointId: string, x: number, y: number, persist?: boolean) => void;
  onDeletePoint?: (pointId: string) => void;
  onBeginPointInteraction?: () => void;
}) {
  if (!points.length) return null;

  const viewWidth = imageWidth ?? 100;
  const viewHeight = imageHeight ?? 100;
  const markerScale = (Math.max(viewWidth, viewHeight) / 1100) * markerScaleMultiplier;
  const dragRef = useRef<{
    pointId: string;
    pointerId: number;
    moved: boolean;
  } | null>(null);

  const eventToPercent = (event: React.PointerEvent<SVGSVGElement>) => {
    const svg = event.currentTarget;
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    const transformed = point.matrixTransform(svg.getScreenCTM()?.inverse());
    return {
      x: clamp((transformed.x / viewWidth) * 100, 0, 100),
      y: clamp((transformed.y / viewHeight) * 100, 0, 100),
    };
  };

  return (
    <svg
      className="absolute inset-0 h-full w-full overflow-visible pointer-events-none"
      viewBox={`0 0 ${viewWidth} ${viewHeight}`}
      preserveAspectRatio="xMidYMid meet"
      onClick={(event) => {
        if (dragRef.current) {
          event.preventDefault();
          event.stopPropagation();
        }
      }}
      onPointerMove={(event) => {
        const drag = dragRef.current;
        if (!drag || drag.pointerId !== event.pointerId || !onMovePoint) return;
        onBeginPointInteraction?.();
        event.preventDefault();
        event.stopPropagation();
        drag.moved = true;
        const next = eventToPercent(event);
        onMovePoint(drag.pointId, next.x, next.y, false);
      }}
      onPointerUp={(event) => {
        const drag = dragRef.current;
        if (!drag || drag.pointerId !== event.pointerId) return;
        onBeginPointInteraction?.();
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.releasePointerCapture(event.pointerId);
        dragRef.current = null;
        if (drag.moved && onMovePoint) {
          const next = eventToPercent(event);
          onMovePoint(drag.pointId, next.x, next.y, true);
        } else if (onSelectPoint) {
          onSelectPoint(drag.pointId);
        }
      }}
      onPointerCancel={(event) => {
        const drag = dragRef.current;
        if (!drag || drag.pointerId !== event.pointerId) return;
        dragRef.current = null;
      }}
    >
      {points.map((point) => {
        const complete = showCompletion && isPointComplete(point);
        const selected = point.id === selectedPointId;
        const x = (point.x / 100) * viewWidth;
        const y = (point.y / 100) * viewHeight;

        return (
          <g
            key={point.id}
            transform={`translate(${x} ${y}) scale(${markerScale})`}
            onPointerDown={(event) => {
              if (!interactive) return;
              event.preventDefault();
              event.stopPropagation();
              onBeginPointInteraction?.();
              event.currentTarget.ownerSVGElement?.setPointerCapture(event.pointerId);
              dragRef.current = {
                pointId: point.id,
                pointerId: event.pointerId,
                moved: false,
              };
            }}
            onClick={(event) => {
              if (!interactive) return;
              event.preventDefault();
              event.stopPropagation();
            }}
            className={interactive ? "pointer-events-auto" : undefined}
            style={{ cursor: interactive ? "grab" : "default", touchAction: "none" }}
          >
            <circle
              r={selected ? 42 : 34}
              fill={
                complete
                  ? "rgba(5, 150, 105, 0.16)"
                  : selected
                    ? "rgba(249, 115, 22, 0.18)"
                    : "rgba(99, 102, 241, 0.16)"
              }
            />
            <path
              d="M 0 -28 C 15.5 -28 28 -15.5 28 0 C 28 19.5 0 48 0 48 C 0 48 -28 19.5 -28 0 C -28 -15.5 -15.5 -28 0 -28 Z"
              fill={complete ? "#059669" : selected ? "#f97316" : "#6366f1"}
              stroke="#ffffff"
              strokeWidth="4"
              vectorEffect="non-scaling-stroke"
            />
            <circle r="10" cy="-7" fill="#ffffff" />
            <text
              x="0"
              y="66"
              textAnchor="middle"
              fontSize="18"
              fontWeight="700"
              fill={complete ? "#065f46" : "#312e81"}
              paintOrder="stroke"
              stroke="#ffffff"
              strokeWidth="4"
            >
              {point.name || labelForNodeId(point.id)}
            </text>
            {selected && onDeletePoint ? (
              <g
                transform="translate(42 -42)"
                onPointerDown={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  onBeginPointInteraction?.();
                }}
                onPointerUp={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  onDeletePoint(point.id);
                }}
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                }}
                className="pointer-events-auto"
                style={{ cursor: "pointer" }}
              >
                <circle r="20" fill="#ffffff" stroke="#ef4444" strokeWidth="4" />
                <path
                  d="M -8 -8 L 8 8 M 8 -8 L -8 8"
                  stroke="#ef4444"
                  strokeWidth="4.5"
                  strokeLinecap="round"
                />
              </g>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

function GraphEdgeOverlay({
  edges,
  pointLookup,
  imageWidth,
  imageHeight,
  selectedEdgeId,
  onSelectEdge,
}: {
  edges: DisplayEdge[];
  pointLookup: Map<string, Point>;
  imageWidth?: number;
  imageHeight?: number;
  selectedEdgeId: string | null;
  onSelectEdge: (edgeId: string) => void;
}) {
  if (!edges.length) return null;

  const viewWidth = imageWidth ?? 100;
  const viewHeight = imageHeight ?? 100;
  const baseStrokeWidth = Math.max(viewWidth, viewHeight) / 180;

  return (
    <svg
      className="absolute inset-0 h-full w-full pointer-events-auto"
      viewBox={`0 0 ${viewWidth} ${viewHeight}`}
      preserveAspectRatio="xMidYMid meet"
    >
      {edges.map((edge) => {
        const a = pointLookup.get(edge.a);
        const b = pointLookup.get(edge.b);
        if (!a || !b) return null;
        const selected = edge.id === selectedEdgeId;
        return (
          <g key={edge.id}>
            <line
              x1={(a.x / 100) * viewWidth}
              y1={(a.y / 100) * viewHeight}
              x2={(b.x / 100) * viewWidth}
              y2={(b.y / 100) * viewHeight}
              stroke="transparent"
              strokeWidth={baseStrokeWidth * 2.2}
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
              onClick={(event) => {
                event.stopPropagation();
                onSelectEdge(edge.id);
              }}
              style={{ cursor: "pointer" }}
            />
            <line
              x1={(a.x / 100) * viewWidth}
              y1={(a.y / 100) * viewHeight}
              x2={(b.x / 100) * viewWidth}
              y2={(b.y / 100) * viewHeight}
              stroke={selected ? "#f97316" : "#0f172a"}
              strokeOpacity={selected ? 0.95 : 0.68}
              strokeWidth={selected ? baseStrokeWidth * 1.2 : baseStrokeWidth}
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
              pointerEvents="none"
            />
          </g>
        );
      })}
    </svg>
  );
}

function loadImageElement(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Could not load the floor image for graph suggestions."));
    image.src = src;
  });
}

function estimateWallCrossingRatio(
  imageData: ImageData,
  start: { x: number; y: number },
  end: { x: number; y: number },
) {
  const offsets = [-4, 0, 4];
  let darkSamples = 0;
  let totalSamples = 0;

  offsets.forEach((offset) => {
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    const length = Math.max(Math.hypot(dx, dy), 1);
    const normalX = (-dy / length) * offset;
    const normalY = (dx / length) * offset;
    const samples = Math.max(Math.ceil(length / 6), 12);

    for (let index = 0; index <= samples; index += 1) {
      const t = index / samples;
      const x = Math.round(start.x + dx * t + normalX);
      const y = Math.round(start.y + dy * t + normalY);
      if (x < 0 || y < 0 || x >= imageData.width || y >= imageData.height) {
        continue;
      }
      const offsetIndex = (y * imageData.width + x) * 4;
      const r = imageData.data[offsetIndex];
      const g = imageData.data[offsetIndex + 1];
      const b = imageData.data[offsetIndex + 2];
      const brightness = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      if (brightness < 185) {
        darkSamples += 1;
      }
      totalSamples += 1;
    }
  });

  if (totalSamples === 0) return 1;
  return darkSamples / totalSamples;
}

function RoomExtractionSummary({
  rooms,
  warnings,
  selectedRoomId,
  onSelectRoom,
  onRenameRoom,
  onChangeRoomType,
  onDeleteRoom,
}: {
  rooms: ExtractedRoom[];
  warnings: string[];
  selectedRoomId: string | null;
  onSelectRoom: (roomId: string) => void;
  onRenameRoom: (label: string) => void;
  onChangeRoomType: (type: string) => void;
  onDeleteRoom: () => void;
}) {
  const selectedRoom = rooms.find((room) => room.id === selectedRoomId);

  return (
    <div className="space-y-3 rounded-xl border border-border bg-card p-4">
      <div>
        <p className="text-sm font-semibold text-foreground">
          {rooms.length ? `${rooms.length} room candidates found` : "No room candidates found"}
        </p>
        <p className="text-sm text-muted-foreground">
          These shapes come from the local floorplan parser. You can still place guide points anywhere.
        </p>
      </div>

      {selectedRoom ? (
        <div className="space-y-3 rounded-lg border border-border bg-background p-3 text-sm">
          <div>
            <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Label
            </label>
            <input
              value={selectedRoom.label}
              onChange={(event) => onRenameRoom(event.target.value)}
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Type
            </label>
            <select
              value={selectedRoom.type}
              onChange={(event) => onChangeRoomType(event.target.value)}
              className="w-full rounded-lg border border-border bg-card px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
            >
              {["room", "office", "conference", "lab", "storage", "service", "elevator", "stair", "building_service", "open_area", "circulation"].map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-start justify-between gap-3">
            <p className="text-muted-foreground">
              {selectedRoom.text || "No OCR text found for this room."}
            </p>
            <button
              type="button"
              onClick={onDeleteRoom}
              className="shrink-0 rounded-lg border border-border bg-card px-3 py-2 font-semibold text-foreground hover:bg-accent"
            >
              Delete
            </button>
          </div>
        </div>
      ) : null}

      {rooms.length ? (
        <div className="grid max-h-56 grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3">
          {rooms.map((room) => (
            <button
              key={room.id}
              type="button"
              onClick={() => onSelectRoom(room.id)}
              className={`rounded-lg border px-3 py-2 text-left text-sm font-semibold ${
                room.id === selectedRoomId
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-background text-foreground"
              }`}
            >
              <span className="block truncate">{room.label}</span>
              <span className={`block text-xs font-medium ${room.id === selectedRoomId ? "text-primary-foreground/80" : "text-muted-foreground"}`}>
                {room.type}
              </span>
            </button>
          ))}
        </div>
      ) : null}

      {warnings.map((warning) => (
        <p key={warning} className="text-sm text-muted-foreground">
          {warning}
        </p>
      ))}
    </div>
  );
}
