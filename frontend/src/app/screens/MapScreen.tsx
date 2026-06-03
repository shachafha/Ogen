import { useEffect, useMemo, useRef, useState } from "react";
import { Camera, MapPin, Navigation, Route, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { HamburgerMenu } from "../components/HamburgerMenu";
import { getSelectedFloorId, setSelectedFloorId } from "../lib/floorSelection";
import { getFloorById, useAvailableFloors } from "../lib/floors";
import { useFloorRooms } from "../hooks/useFloorRooms";
import { useFloorGraph } from "../hooks/useFloorGraph";
import { RoomLayer } from "../components/RoomLayer";
import {
  localizeFromImage,
  navigateFromKnownLocation,
  type LocalizationApiResult,
  type NavigationPlanApiResult,
} from "../lib/api";

const ogenLogo = "/logo.png";

type LocateState = "idle" | "locating" | "found";
type LocateMode = "fresh" | "preserve-navigation";
type DestinationPickerMode = "map" | "list";

interface PendingMapPick {
  x: number;
  y: number;
}

interface LocatedMarker {
  nodeId: string;
  nodeName: string;
  facingDirection: string;
  distanceM: number | null;
  relativeLocation: string;
  usedDistanceProjection: boolean;
  x: number;
  y: number;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

function getTouchDistance(touches: React.TouchList) {
  const [a, b] = [touches[0], touches[1]];
  return Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY);
}

function getTouchMidpoint(touches: React.TouchList) {
  const [a, b] = [touches[0], touches[1]];
  return {
    x: (a.clientX + b.clientX) / 2,
    y: (a.clientY + b.clientY) / 2,
  };
}

function clampOffset(scale: number, width: number, height: number, offsetX: number, offsetY: number) {
  const maxX = ((scale - 1) * width) / 2;
  const maxY = ((scale - 1) * height) / 2;
  return {
    x: clamp(offsetX, -maxX, maxX),
    y: clamp(offsetY, -maxY, maxY),
  };
}

function directionToUnitVector(direction: string) {
  switch (direction.toLowerCase()) {
    case "north":
      return { x: 0, y: -1 };
    case "south":
      return { x: 0, y: 1 };
    case "east":
      return { x: 1, y: 0 };
    case "west":
      return { x: -1, y: 0 };
    default:
      return { x: 0, y: 0 };
  }
}

function fallbackPointLabel(nodeId: string) {
  const match = /^node_(\d+)$/i.exec(nodeId.trim());
  return match ? `Point ${match[1]}` : nodeId;
}

function pointLabelForNode(
  nodeId: string,
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>,
) {
  return displayNodes.find((node) => node.id === nodeId)?.name ?? fallbackPointLabel(nodeId);
}

function formatNavigationText(
  text: string,
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>,
) {
  return text
    .replace(/\bnode_(\d+)\b/gi, (match) => pointLabelForNode(match, displayNodes))
    .replace(/\bnodes\b/g, "points")
    .replace(/\bNodes\b/g, "Points")
    .replace(/\bnode\b/g, "point")
    .replace(/\bNode\b/g, "Point");
}

function formatNavigationPlan(
  plan: NavigationPlanApiResult,
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>,
): NavigationPlanApiResult {
  return {
    ...plan,
    overview: formatNavigationText(plan.overview, displayNodes),
    route: {
      ...plan.route,
      target: {
        ...plan.route.target,
        label: formatNavigationText(plan.route.target.label, displayNodes),
      },
      final_approach: plan.route.final_approach
        ? {
            ...plan.route.final_approach,
            instruction: formatNavigationText(plan.route.final_approach.instruction, displayNodes),
          }
        : null,
    },
    steps: plan.steps.map((step) => ({
      ...step,
      instruction: formatNavigationText(step.instruction, displayNodes),
    })),
  };
}

function formatStepCount(steps: number | null) {
  if (steps == null) return null;
  return `${steps} step${steps === 1 ? "" : "s"}`;
}

function formatDistanceMeters(distanceM: number | null) {
  if (distanceM == null) return null;
  if (distanceM < 1) return `${distanceM.toFixed(1)} meters`;
  return `${distanceM.toFixed(1)} meters`;
}

function capitalizeText(text: string) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

function buildInstructionCopy(
  step: NavigationPlanApiResult["steps"][number] | null,
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>,
) {
  if (!step) {
    return {
      primary: "Choose a destination",
      secondary: null as string | null,
      detail: null as string | null,
    };
  }

  const turnHint = step.turn_hint?.toLowerCase() ?? "";
  const direction = step.direction?.toLowerCase() ?? "";
  let primary = "Continue straight";

  if (turnHint.includes("left")) {
    primary = "Turn left";
  } else if (turnHint.includes("right")) {
    primary = "Turn right";
  } else if (turnHint.includes("u-turn")) {
    primary = "Turn around";
  } else if (direction) {
    primary = direction === "left" ? "Turn left" : direction === "right" ? "Turn right" : "Go straight";
  } else if (step.instruction) {
    const firstClause = step.instruction.split(/[,.]/)[0] ?? step.instruction;
    primary = capitalizeText(
      firstClause
        .replace(/\bcontinue north\b/gi, "go straight")
        .replace(/\bcontinue south\b/gi, "go straight")
        .replace(/\bcontinue east\b/gi, "go straight")
        .replace(/\bcontinue west\b/gi, "go straight"),
    );
  }

  const stepCount = formatStepCount(step.approx_steps);
  const distance = formatDistanceMeters(step.distance_m);
  const secondary =
    distance != null ? `Walk about ${distance}` : stepCount != null ? `Walk about ${stepCount}` : null;

  const fromLabel = step.from_node_id ? pointLabelForNode(step.from_node_id, displayNodes) : null;
  const toLabel = step.to_node_id ? pointLabelForNode(step.to_node_id, displayNodes) : null;
  const detail = fromLabel && toLabel ? `${fromLabel} to ${toLabel}` : null;

  return { primary, secondary, detail };
}

function reachableNodeIdsFrom(
  originNodeId: string | null | undefined,
  edges: Array<{ a: string; b: string }> | undefined,
) {
  if (!originNodeId || !edges?.length) return new Set<string>();

  const adjacency = new Map<string, Set<string>>();
  for (const edge of edges) {
    if (!edge.a || !edge.b) continue;
    if (!adjacency.has(edge.a)) adjacency.set(edge.a, new Set());
    if (!adjacency.has(edge.b)) adjacency.set(edge.b, new Set());
    adjacency.get(edge.a)?.add(edge.b);
    adjacency.get(edge.b)?.add(edge.a);
  }

  const reachable = new Set<string>();
  const queue = adjacency.has(originNodeId) ? [originNodeId] : [];
  while (queue.length) {
    const nodeId = queue.shift();
    if (!nodeId || reachable.has(nodeId)) continue;
    reachable.add(nodeId);
    for (const nextNodeId of adjacency.get(nodeId) ?? []) {
      if (!reachable.has(nextNodeId)) queue.push(nextNodeId);
    }
  }
  return reachable;
}

function projectLocatedMarker({
  localization,
  displayNodes,
  floorMetersPerPixel,
  imageWidth,
  imageHeight,
}: {
  localization: LocalizationApiResult;
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>;
  floorMetersPerPixel: number | null;
  imageWidth: number | null;
  imageHeight: number | null;
}): LocatedMarker {
  const nodeId = localization.prediction.node_id;
  const anchor = displayNodes.find((node) => node.id === nodeId) ?? displayNodes[0];
  const anchorX = anchor?.x ?? 50;
  const anchorY = anchor?.y ?? 50;
  const distanceM = localization.distance?.distance_m ?? null;

  let x = anchorX;
  let y = anchorY;
  let usedDistanceProjection = false;

  if (
    distanceM != null &&
    floorMetersPerPixel &&
    floorMetersPerPixel > 0 &&
    imageWidth &&
    imageHeight
  ) {
    const distancePixels = distanceM / floorMetersPerPixel;
    const unit = directionToUnitVector(localization.prediction.facing_direction);
    x = clamp(anchorX + (distancePixels * unit.x * 100) / imageWidth, 0, 100);
    y = clamp(anchorY + (distancePixels * unit.y * 100) / imageHeight, 0, 100);
    usedDistanceProjection = true;
  }

  return {
    nodeId,
    nodeName: anchor?.name ?? `Point ${localization.prediction.location}`,
    facingDirection: localization.prediction.facing_direction,
    distanceM,
    relativeLocation: localization.distance?.relative_location ?? "",
    usedDistanceProjection,
    x,
    y,
  };
}

export function MapScreen() {
  const { floors } = useAvailableFloors();
  const [selectedFloorId, setSelectedFloorIdState] = useState<string | null>(null);
  const [locateState, setLocateState] = useState<LocateState>("idle");
  const [destinationPickerOpen, setDestinationPickerOpen] = useState(false);
  const [destinationPickerMode, setDestinationPickerMode] =
    useState<DestinationPickerMode>("map");
  const [destinationId, setDestinationId] = useState<string | null>(null);
  const [pendingDestinationId, setPendingDestinationId] = useState<string | null>(null);
  const [pendingMapPick, setPendingMapPick] = useState<PendingMapPick | null>(null);
  const [locatedMarker, setLocatedMarker] = useState<LocatedMarker | null>(null);
  const [locateError, setLocateError] = useState<string | null>(null);
  const [navigationPlan, setNavigationPlan] = useState<NavigationPlanApiResult | null>(null);
  const [navigationError, setNavigationError] = useState<string | null>(null);
  const [navigationStepIndex, setNavigationStepIndex] = useState(0);
  const [locateMode, setLocateMode] = useState<LocateMode>("fresh");
  const [floorImageSize, setFloorImageSize] = useState<{ width: number; height: number } | null>(null);
  const locateInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSelectedFloorIdState(getSelectedFloorId());
  }, []);

  const floor = selectedFloorId ? getFloorById(floors, selectedFloorId) : undefined;
  const { roomsData } = useFloorRooms(floor?.id);
  const { graph } = useFloorGraph(floor?.id);
  const displayNodes = useMemo(
    () =>
      graph && Object.keys(graph.nodes).length
        ? Object.values(graph.nodes)
            .sort((a, b) => (a.location ?? 0) - (b.location ?? 0))
            .map((node, index) => ({
              id: node.id,
              name: `Point ${index + 1}`,
              x: node.x,
              y: node.y,
            }))
        : floor?.nodes ?? [],
    [graph, floor?.nodes],
  );
  const currentLocation = displayNodes[1] ?? displayNodes[0];
  const activeLocationNodeId = locatedMarker?.nodeId ?? currentLocation?.id ?? null;
  const routeNodes = navigationPlan?.route.waypoints ?? [];
  const currentNavigationStep =
    navigationPlan?.steps.length
      ? navigationPlan.steps[clamp(navigationStepIndex, 0, navigationPlan.steps.length - 1)]
      : null;
  const reachableDestinationIds = useMemo(
    () => reachableNodeIdsFrom(activeLocationNodeId, graph?.edges),
    [activeLocationNodeId, graph?.edges],
  );
  const destinationOptions = useMemo(
    () =>
      displayNodes.filter(
        (node) => node.id !== activeLocationNodeId && reachableDestinationIds.has(node.id),
      ),
    [displayNodes, activeLocationNodeId, reachableDestinationIds],
  );
  const navigationUnavailableMessage =
    displayNodes.length < 2
      ? "Navigation is not available for this floor yet."
      : !graph?.edges?.length
        ? "Navigation is not available for this floor yet."
        : destinationOptions.length === 0
          ? "No reachable destinations are available from your current location."
          : null;
  const canNavigateOnFloor = navigationUnavailableMessage == null;

  const handleSelectFloor = (floorId: string) => {
    setSelectedFloorIdState(floorId);
    setSelectedFloorId(floorId);
    setLocateState("idle");
    setLocatedMarker(null);
    setLocateError(null);
    setNavigationPlan(null);
    setNavigationError(null);
    setNavigationStepIndex(0);
    setDestinationId(null);
    setDestinationPickerOpen(false);
    setFloorImageSize(null);
  };

  const clearNavigationState = () => {
    setNavigationPlan(null);
    setNavigationError(null);
    setNavigationStepIndex(0);
    setDestinationId(null);
    setPendingDestinationId(null);
    setPendingMapPick(null);
    setDestinationPickerOpen(false);
  };

  const clearScreen = () => {
    setLocateState("idle");
    setLocatedMarker(null);
    setLocateError(null);
    clearNavigationState();
  };

  const localize = (mode: LocateMode) => {
    setLocateMode(mode);
    locateInputRef.current?.click();
  };

  const handleLocalizeImage = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || !floor) return;

    if (locateMode === "fresh") {
      clearNavigationState();
      setLocatedMarker(null);
      setLocateError(null);
    }

    setLocateState("locating");
    setLocateError(null);
    try {
      const result = await localizeFromImage(floor.id, {
        image: file,
        includeDistance: true,
      });
      const marker = projectLocatedMarker({
        localization: result,
        displayNodes,
        floorMetersPerPixel: floor.metersPerPixel ?? null,
        imageWidth: roomsData?.image.width ?? floorImageSize?.width ?? null,
        imageHeight: roomsData?.image.height ?? floorImageSize?.height ?? null,
      });
      setLocatedMarker(marker);
      setLocateState("found");
      if (locateMode === "fresh") {
        setNavigationPlan(null);
        setNavigationError(null);
        setNavigationStepIndex(0);
      }
    } catch (error) {
      setLocateState(locateMode === "fresh" ? "idle" : locatedMarker ? "found" : "idle");
      setLocateError(error instanceof Error ? error.message : "Could not locate from this image.");
    } finally {
      event.target.value = "";
    }
  };

  const startNavigation = (nextDestinationId: string) => {
    const nextDestination = displayNodes.find((node) => node.id === nextDestinationId);
    if (!canNavigateOnFloor) {
      setDestinationId(null);
      setNavigationPlan(null);
      setNavigationError(navigationUnavailableMessage ?? "Navigation is unavailable on this floor.");
      setNavigationStepIndex(0);
      setDestinationPickerOpen(false);
      return;
    }
    if (!activeLocationNodeId) {
      setDestinationId(null);
      setNavigationPlan(null);
      setNavigationError("Locate yourself first, then choose a destination.");
      setNavigationStepIndex(0);
      setDestinationPickerOpen(false);
      return;
    }
    if (nextDestinationId === activeLocationNodeId) {
      setDestinationId(null);
      setNavigationPlan(null);
      setNavigationError(`You are already at ${nextDestination?.name ?? "that point"}. Choose a different destination.`);
      setNavigationStepIndex(0);
      setPendingDestinationId(null);
      setPendingMapPick(null);
      setDestinationPickerOpen(false);
      return;
    }
    if (!reachableDestinationIds.has(nextDestinationId)) {
      setDestinationId(null);
      setNavigationPlan(null);
      setNavigationError(`${nextDestination?.name ?? "That point"} is not connected to your current point.`);
      setNavigationStepIndex(0);
      setPendingDestinationId(null);
      setPendingMapPick(null);
      setDestinationPickerOpen(false);
      return;
    }
    setDestinationId(nextDestinationId);
    setPendingDestinationId(null);
    setPendingMapPick(null);
    setDestinationPickerOpen(false);
    setNavigationError(null);
    setNavigationStepIndex(0);
  };

  const openDestinationPicker = (mode: DestinationPickerMode = "map") => {
    if (!canNavigateOnFloor) {
      setNavigationError(navigationUnavailableMessage ?? "Navigation is unavailable on this floor.");
      setNavigationPlan(null);
      setDestinationId(null);
      setNavigationStepIndex(0);
      return;
    }
    setDestinationPickerMode(mode);
    setPendingDestinationId(destinationId);
    setPendingMapPick(null);
    setDestinationPickerOpen(true);
  };

  const closeDestinationPicker = () => {
    setDestinationPickerOpen(false);
    setPendingDestinationId(null);
    setPendingMapPick(null);
  };

  const pendingDestination = displayNodes.find((node) => node.id === pendingDestinationId) ?? null;

  useEffect(() => {
    if (!floor || !destinationId || !activeLocationNodeId) {
      setNavigationPlan(null);
      setNavigationError(null);
      setNavigationStepIndex(0);
      return;
    }

    let cancelled = false;
    const destinationNode = displayNodes.find((node) => node.id === destinationId);

    navigateFromKnownLocation(floor.id, {
      currentNodeId: activeLocationNodeId,
      currentFacingDirection: locatedMarker?.facingDirection ?? null,
      targetNodeId: destinationId,
      targetLabel: destinationNode?.name ?? "destination",
    })
      .then((plan) => {
        if (cancelled) return;
        const formattedPlan = formatNavigationPlan(plan, displayNodes);
        setNavigationPlan(formattedPlan);
        setNavigationStepIndex(0);
        setNavigationError(null);
      })
      .catch((error) => {
        if (cancelled) return;
        setNavigationPlan(null);
        const message = error instanceof Error ? error.message : "Could not build the route.";
        setNavigationError(formatNavigationText(message, displayNodes));
        setNavigationStepIndex(0);
      });

    return () => {
      cancelled = true;
    };
  }, [floor, destinationId, activeLocationNodeId, locatedMarker?.facingDirection, displayNodes]);

  const hasLocatedPosition = Boolean(locatedMarker);
  const hasActiveNavigation = Boolean(destinationId || navigationPlan || navigationError);
  const isPlanningNavigation = Boolean(destinationId && !navigationPlan && !navigationError);
  const isAlreadyAtDestination = Boolean(navigationPlan && navigationPlan.steps.length === 0);
  const instructionCopy = buildInstructionCopy(currentNavigationStep, displayNodes);
  const locationTitle =
    locateState === "locating"
      ? "Finding your spot..."
      : locateError
        ? "Location uncertain"
        : locatedMarker
          ? locatedMarker.distanceM != null
            ? `Located at ${locatedMarker.nodeName}`
            : `Approximate location near ${locatedMarker.nodeName}`
          : "Ready to locate";
  const locationDetail =
    locateState === "locating"
      ? "Looking for stable details nearby."
      : locateError
        ? locateError
        : locatedMarker
          ? locatedMarker.distanceM != null
            ? `Facing ${locatedMarker.facingDirection} · ${Math.abs(locatedMarker.distanceM).toFixed(1)}m away`
            : "Approximate result. Relocalize if this does not look right."
          : "Use Locate to find your position on this floor.";

  return (
    <main className="relative min-h-screen overflow-hidden bg-background">
      <HamburgerMenu selectedFloorId={floor?.id} onSelectFloor={handleSelectFloor} />
      <input
        ref={locateInputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleLocalizeImage}
      />

      {!floor ? (
        <section className="flex min-h-screen items-center justify-center bg-background px-6 text-center">
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="max-w-sm">
            <img src={ogenLogo} alt="Ogen" className="mx-auto mb-8 h-20 w-auto" />
            <h1 className="mb-3 text-3xl font-bold">Start with a floor</h1>
            <p className="mb-8 text-muted-foreground">
              Open the menu, choose a building and floor, then use the map to find yourself or start a route.
            </p>
            <div className="space-y-3 rounded-3xl border border-border bg-card p-5 text-left shadow-sm">
              <p className="font-semibold">How to use Ogen</p>
              <p className="text-sm text-muted-foreground">1. Choose a building and floor from the menu.</p>
              <p className="text-sm text-muted-foreground">2. Tap Locate to place yourself on the map.</p>
              <p className="text-sm text-muted-foreground">3. Tap Navigate and choose where you want to go.</p>
            </div>
          </motion.div>
        </section>
      ) : (
        <section className="relative min-h-screen bg-background">
          <div className="absolute left-0 right-0 top-0 z-20 bg-card px-6 py-3 text-center shadow-sm backdrop-blur">
            <h1 className="truncate text-lg font-semibold">{floor.name}</h1>
            <p className="truncate text-sm text-muted-foreground">
              {floor.buildingName} · {floor.levelLabel}
            </p>
          </div>

          <FloorMapCanvas
            currentLocationId={locateState === "found" ? activeLocationNodeId : null}
            destinationOriginNodeId={activeLocationNodeId}
            destinationOptionIds={reachableDestinationIds}
            destinationId={destinationId}
            pendingDestinationId={destinationPickerOpen ? pendingDestinationId : null}
            pendingMapPick={destinationPickerOpen ? pendingMapPick : null}
            destinationSelectionEnabled={destinationPickerOpen && destinationPickerMode === "map"}
            floor={floor}
            routeNodes={routeNodes}
            currentSegment={
              currentNavigationStep?.from_node_id && currentNavigationStep?.to_node_id
                ? {
                    fromNodeId: currentNavigationStep.from_node_id,
                    toNodeId: currentNavigationStep.to_node_id,
                  }
                : null
            }
            roomsData={roomsData}
            displayNodes={displayNodes}
            locatedMarker={locateState === "found" ? locatedMarker : null}
            floorImageSize={floorImageSize}
            onFloorImageSize={setFloorImageSize}
            onSelectDestinationNode={(nodeId, mapPick) => {
              if (!destinationPickerOpen || destinationPickerMode !== "map") return;
              setPendingDestinationId(nodeId);
              setPendingMapPick(mapPick);
            }}
          />
          <AnimatePresence mode="wait">
            <motion.div
              key={destinationPickerOpen ? `picker-${destinationPickerMode}` : hasActiveNavigation ? "nav" : "locate"}
              initial={{ y: 24, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ y: 24, opacity: 0 }}
              className="fixed inset-x-0 z-40"
              style={{ bottom: "calc(8px + env(safe-area-inset-bottom, 0px))" }}
            >
              <div
                className={`mx-auto rounded-3xl border border-border bg-card/96 p-4 shadow-2xl backdrop-blur sm:rounded-t-3xl sm:rounded-b-none sm:p-5 ${
                  destinationPickerOpen ? "max-w-xl" : "max-w-3xl"
                }`}
                style={{ paddingBottom: "calc(12px + env(safe-area-inset-bottom, 0px))" }}
              >
                <div className="mx-auto mb-3 h-1.5 w-12 rounded-full bg-muted" />

                {destinationPickerOpen ? (
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-sm font-semibold text-primary">Choose destination</p>
                        <h2 className="text-xl font-bold">Where do you want to go?</h2>
                      </div>
                      <button type="button" onClick={closeDestinationPicker} className="rounded-full p-2 hover:bg-accent" aria-label="Close">
                        <X className="h-5 w-5" />
                      </button>
                    </div>

                    <p className="text-sm text-muted-foreground">Tap map or choose a location</p>

                    <div className="inline-flex rounded-2xl bg-accent p-1">
                      <button
                        type="button"
                        onClick={() => setDestinationPickerMode("map")}
                        className={`rounded-xl px-4 py-2 text-sm font-semibold transition ${
                          destinationPickerMode === "map" ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"
                        }`}
                      >
                        Pick on Map
                      </button>
                      <button
                        type="button"
                        onClick={() => setDestinationPickerMode("list")}
                        className={`rounded-xl px-4 py-2 text-sm font-semibold transition ${
                          destinationPickerMode === "list" ? "bg-card text-foreground shadow-sm" : "text-muted-foreground"
                        }`}
                      >
                        Choose from List
                      </button>
                    </div>

                    {destinationPickerMode === "map" ? (
                      <div className="space-y-3">
                        <p className="text-sm font-semibold">
                          Selected: <span className="text-foreground">{pendingDestination?.name ?? "-"}</span>
                        </p>
                        <div className="flex gap-3">
                          <button
                            type="button"
                            onClick={closeDestinationPicker}
                            className="flex-1 rounded-2xl border border-border px-4 py-3 text-sm font-semibold text-foreground transition hover:bg-accent"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => pendingDestinationId && startNavigation(pendingDestinationId)}
                            disabled={!pendingDestinationId}
                            className="flex-1 rounded-2xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground transition disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            Start Navigation
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
                        {destinationOptions
                          .map((node) => (
                            <button
                              key={node.id}
                              type="button"
                              onClick={() => startNavigation(node.id)}
                              className="flex w-full items-center justify-between rounded-2xl border border-border p-4 text-left hover:border-primary hover:bg-accent"
                            >
                              <span className="font-semibold">{node.name}</span>
                              <Navigation className="h-5 w-5 text-muted-foreground" />
                            </button>
                          ))}
                      </div>
                    )}
                  </div>
                ) : hasActiveNavigation ? (
                  <div className="space-y-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex-1">
                        <p className="text-sm font-semibold text-primary">
                          {isPlanningNavigation
                            ? "Navigation"
                            : currentNavigationStep && navigationPlan
                            ? `Step ${navigationStepIndex + 1} of ${navigationPlan.steps.length}`
                            : "Navigation"}
                        </p>
                        <h2 className="text-3xl font-bold leading-tight">
                          {navigationError
                            ? "Route unavailable"
                            : isPlanningNavigation
                              ? "Planning your route..."
                              : isAlreadyAtDestination
                                ? "You are already there"
                                : instructionCopy.primary}
                        </h2>
                        {navigationError ? (
                          <p className="mt-1 text-base text-muted-foreground">{navigationError}</p>
                        ) : isAlreadyAtDestination && navigationPlan ? (
                          <p className="mt-1 text-base text-muted-foreground">{navigationPlan.overview}</p>
                        ) : !isPlanningNavigation && instructionCopy.secondary ? (
                          <p className="mt-1 text-base text-muted-foreground">{instructionCopy.secondary}</p>
                        ) : null}
                        {!isPlanningNavigation && instructionCopy.detail ? (
                          <p className="mt-2 text-sm text-muted-foreground">{instructionCopy.detail}</p>
                        ) : isPlanningNavigation ? (
                          <p className="mt-1 text-base text-muted-foreground">
                            Building directions to {pointLabelForNode(destinationId ?? "", displayNodes)}.
                          </p>
                        ) : null}
                      </div>
                      <button type="button" className="rounded-full p-2 hover:bg-accent" aria-label="Navigation detail">
                        <Route className="h-5 w-5" />
                      </button>
                    </div>

                    {navigationPlan && navigationPlan.steps.length > 1 ? (
                      <div className="flex items-center gap-2">
                        {navigationPlan.steps.map((_, index) => (
                          <span
                            key={index}
                            className={`h-2.5 flex-1 rounded-full ${
                              index <= navigationStepIndex ? "bg-primary" : "bg-accent"
                            }`}
                          />
                        ))}
                      </div>
                    ) : null}

                    {!navigationError ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (!navigationPlan) return;
                          const nextIndex = clamp(navigationStepIndex + 1, 0, navigationPlan.steps.length - 1);
                          setNavigationStepIndex(nextIndex);
                        }}
                        disabled={!navigationPlan || navigationStepIndex >= navigationPlan.steps.length - 1}
                        className="w-full rounded-2xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground transition disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Next Step
                      </button>
                    ) : null}

                    <div className="grid grid-cols-3 gap-3">
                      <button
                        type="button"
                        onClick={() => localize("preserve-navigation")}
                        className="rounded-2xl border border-border px-3 py-3 text-sm font-semibold hover:bg-accent"
                      >
                        Relocalize
                      </button>
                      <button
                        type="button"
                        onClick={() => openDestinationPicker("map")}
                        disabled={!canNavigateOnFloor}
                        className="rounded-2xl border border-border px-3 py-3 text-sm font-semibold hover:bg-accent"
                      >
                        Change
                      </button>
                      <button
                        type="button"
                        onClick={clearScreen}
                        className="rounded-2xl border border-border px-3 py-3 text-sm font-semibold hover:bg-accent"
                      >
                        Reset
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-4">
                    <div className="flex items-start gap-3">
                      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                        {hasLocatedPosition ? <MapPin className="h-5 w-5" /> : <Camera className="h-5 w-5" />}
                      </div>
                      <div className="flex-1">
                        <p className="text-sm font-semibold text-primary">Current location</p>
                        <h2 className="text-2xl font-bold">{locationTitle}</h2>
                        <p className="mt-1 text-sm text-muted-foreground">{locationDetail}</p>
                      </div>
                    </div>

                    {hasLocatedPosition ? (
                      <>
                        <div className="grid grid-cols-3 gap-3">
                          <button
                            type="button"
                            onClick={() => openDestinationPicker("map")}
                            disabled={!canNavigateOnFloor}
                            className="rounded-2xl bg-primary px-3 py-3 text-sm font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            Navigate
                          </button>
                          <button
                            type="button"
                            onClick={() => localize("fresh")}
                            className="rounded-2xl border border-border px-3 py-3 text-sm font-semibold hover:bg-accent"
                          >
                            Relocalize
                          </button>
                          <button
                            type="button"
                            onClick={clearScreen}
                            className="rounded-2xl border border-border px-3 py-3 text-sm font-semibold hover:bg-accent"
                          >
                            Reset
                          </button>
                        </div>
                        {!canNavigateOnFloor ? (
                          <p className="text-sm text-muted-foreground">{navigationUnavailableMessage}</p>
                        ) : null}
                      </>
                    ) : (
                      <button
                        type="button"
                        onClick={() => localize("fresh")}
                        disabled={locateState === "locating"}
                        className="w-full rounded-2xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {locateState === "locating" ? "Locating..." : "Locate"}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </motion.div>
          </AnimatePresence>
        </section>
      )}
    </main>
  );
}

function FloorMapCanvas({
  floor,
  currentLocationId,
  destinationOriginNodeId,
  destinationOptionIds,
  destinationId,
  pendingDestinationId,
  pendingMapPick,
  destinationSelectionEnabled,
  routeNodes,
  currentSegment,
  roomsData,
  displayNodes,
  locatedMarker,
  floorImageSize,
  onFloorImageSize,
  onSelectDestinationNode,
}: {
  floor: NonNullable<ReturnType<typeof getFloorById>>;
  currentLocationId: string | null | undefined;
  destinationOriginNodeId: string | null | undefined;
  destinationOptionIds: Set<string>;
  destinationId: string | null;
  pendingDestinationId: string | null;
  pendingMapPick: PendingMapPick | null;
  destinationSelectionEnabled: boolean;
  routeNodes: string[];
  currentSegment: { fromNodeId: string; toNodeId: string } | null;
  roomsData: ReturnType<typeof useFloorRooms>["roomsData"];
  displayNodes: Array<{ id: string; name: string; x?: number; y?: number }>;
  locatedMarker: LocatedMarker | null;
  floorImageSize: { width: number; height: number } | null;
  onFloorImageSize: (size: { width: number; height: number }) => void;
  onSelectDestinationNode?: (nodeId: string, mapPick: PendingMapPick) => void;
}) {
  const nodeById = new Map(displayNodes.map((node) => [node.id, node]));
  const viewWidth = roomsData?.image.width ?? floorImageSize?.width ?? 1000;
  const viewHeight = roomsData?.image.height ?? floorImageSize?.height ?? 1000;
  const routePolylinePoints = routeNodes
    .map((nodeId) => nodeById.get(nodeId))
    .filter((node): node is NonNullable<typeof node> => Boolean(node))
    .map((node) => `${((node.x ?? 50) / 100) * viewWidth},${((node.y ?? 50) / 100) * viewHeight}`)
    .join(" ");
  const currentSegmentStart = currentSegment ? nodeById.get(currentSegment.fromNodeId) : undefined;
  const currentSegmentEnd = currentSegment ? nodeById.get(currentSegment.toNodeId) : undefined;
  const mapRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [mapScale, setMapScale] = useState(1);
  const [mapOffset, setMapOffset] = useState({ x: 0, y: 0 });
  const gestureRef = useRef<
    | {
        type: "pan";
        startTouch: { x: number; y: number };
        startOffset: { x: number; y: number };
      }
    | {
        type: "pinch";
        startDistance: number;
        startMidpoint: { x: number; y: number };
        startScale: number;
        startOffset: { x: number; y: number };
      }
    | null
  >(null);

  const resetGesture = () => {
    gestureRef.current = null;
  };

  const handleTouchStart = (event: React.TouchEvent<HTMLDivElement>) => {
    const rect = mapRef.current?.getBoundingClientRect();
    if (!rect) return;

    if (event.touches.length === 2) {
      gestureRef.current = {
        type: "pinch",
        startDistance: getTouchDistance(event.touches),
        startMidpoint: getTouchMidpoint(event.touches),
        startScale: mapScale,
        startOffset: mapOffset,
      };
      return;
    }

    if (event.touches.length === 1 && mapScale > 1) {
      gestureRef.current = {
        type: "pan",
        startTouch: {
          x: event.touches[0].clientX,
          y: event.touches[0].clientY,
        },
        startOffset: mapOffset,
      };
    }
  };

  const handleTouchMove = (event: React.TouchEvent<HTMLDivElement>) => {
    const rect = mapRef.current?.getBoundingClientRect();
    if (!rect) return;

    if (event.touches.length === 2) {
      event.preventDefault();
      const currentDistance = getTouchDistance(event.touches);
      const currentMidpoint = getTouchMidpoint(event.touches);
      const currentGesture =
        gestureRef.current?.type === "pinch"
          ? gestureRef.current
          : {
              type: "pinch" as const,
              startDistance: currentDistance,
              startMidpoint: currentMidpoint,
              startScale: mapScale,
              startOffset: mapOffset,
            };
      gestureRef.current = currentGesture;

      const nextScale = clamp(
        currentGesture.startScale * (currentDistance / currentGesture.startDistance),
        1,
        4,
      );
      const centerX = rect.width / 2;
      const centerY = rect.height / 2;
      const scaleRatio = nextScale / currentGesture.startScale;
      const nextOffset = clampOffset(
        nextScale,
        rect.width,
        rect.height,
        currentMidpoint.x -
          rect.left -
          centerX -
          (currentGesture.startMidpoint.x - rect.left - centerX - currentGesture.startOffset.x) *
            scaleRatio,
        currentMidpoint.y -
          rect.top -
          centerY -
          (currentGesture.startMidpoint.y - rect.top - centerY - currentGesture.startOffset.y) *
            scaleRatio,
      );

      setMapScale(nextScale);
      setMapOffset(nextOffset);
      return;
    }

    if (event.touches.length === 1 && gestureRef.current?.type === "pan" && mapScale > 1) {
      event.preventDefault();
      const touch = event.touches[0];
      const nextOffset = clampOffset(
        mapScale,
        rect.width,
        rect.height,
        gestureRef.current.startOffset.x + (touch.clientX - gestureRef.current.startTouch.x),
        gestureRef.current.startOffset.y + (touch.clientY - gestureRef.current.startTouch.y),
      );
      setMapOffset(nextOffset);
    }
  };

  const handleTouchEnd = (event: React.TouchEvent<HTMLDivElement>) => {
    if (event.touches.length === 2) {
      gestureRef.current = {
        type: "pinch",
        startDistance: getTouchDistance(event.touches),
        startMidpoint: getTouchMidpoint(event.touches),
        startScale: mapScale,
        startOffset: mapOffset,
      };
      return;
    }

    if (event.touches.length === 1 && mapScale > 1) {
      gestureRef.current = {
        type: "pan",
        startTouch: {
          x: event.touches[0].clientX,
          y: event.touches[0].clientY,
        },
        startOffset: mapOffset,
      };
      return;
    }

    if (mapScale <= 1) {
      setMapOffset({ x: 0, y: 0 });
    }
    resetGesture();
  };

  const handleMapSelect = (event: React.MouseEvent<SVGSVGElement>) => {
    if (!destinationSelectionEnabled || !onSelectDestinationNode || !svgRef.current) return;
    const svg = svgRef.current;
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    const scale = Math.min(rect.width / viewWidth, rect.height / viewHeight);
    const renderedWidth = viewWidth * scale;
    const renderedHeight = viewHeight * scale;
    const offsetX = (rect.width - renderedWidth) / 2;
    const offsetY = 0;

    const localX = event.clientX - rect.left;
    const localY = event.clientY - rect.top;
    const cursor = {
      x: clamp((localX - offsetX) / scale, 0, viewWidth),
      y: clamp((localY - offsetY) / scale, 0, viewHeight),
    };

    let nearestNodeId: string | null = null;
    let nearestDistance = Number.POSITIVE_INFINITY;

    for (const node of displayNodes) {
      if (node.id === destinationOriginNodeId) continue;
      if (!destinationOptionIds.has(node.id)) continue;
      const nodeX = ((node.x ?? 50) / 100) * viewWidth;
      const nodeY = ((node.y ?? 50) / 100) * viewHeight;
      const distance = Math.hypot(cursor.x - nodeX, cursor.y - nodeY);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearestNodeId = node.id;
      }
    }

    if (nearestNodeId) {
      onSelectDestinationNode(nearestNodeId, {
        x: (cursor.x / viewWidth) * 100,
        y: (cursor.y / viewHeight) * 100,
      });
    }
  };

  return (
    <div
      className="absolute inset-0"
      style={{
        paddingTop: "84px",
        paddingBottom: "calc(148px + env(safe-area-inset-bottom, 0px))",
      }}
    >
      <div
        ref={mapRef}
        className="relative h-full w-full overflow-hidden bg-background"
        style={{ touchAction: "none" }}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        onTouchCancel={handleTouchEnd}
      >
        <div
          className="absolute inset-0"
          style={{
            transform: `translate(${mapOffset.x}px, ${mapOffset.y}px) scale(${mapScale})`,
            transformOrigin: "center center",
          }}
        >
          {floor.imageUrl ? (
            <img
              src={floor.imageUrl}
              alt={floor.name}
              onLoad={(event) => {
                const image = event.currentTarget;
                if (image.naturalWidth && image.naturalHeight) {
                  onFloorImageSize({
                    width: image.naturalWidth,
                    height: image.naturalHeight,
                  });
                }
              }}
              className="absolute inset-0 h-full w-full object-contain object-top opacity-90"
            />
          ) : null}
          <div className="absolute inset-0 opacity-40">
            <svg className="h-full w-full">
              <defs>
                <pattern id="main-map-grid" width="42" height="42" patternUnits="userSpaceOnUse">
                  <path d="M 42 0 L 0 0 0 42" fill="none" stroke="#9A8BCB" strokeWidth="0.7" />
                </pattern>
              </defs>
              <rect width="100%" height="100%" fill="url(#main-map-grid)" />
            </svg>
          </div>

          {roomsData ? (
            <RoomLayer
              imageWidth={roomsData.image.width}
              imageHeight={roomsData.image.height}
              rooms={roomsData.rooms}
              readOnly
            />
          ) : null}

          {routePolylinePoints ? (
            <svg
              className="absolute inset-0 h-full w-full pointer-events-none"
              viewBox={`0 0 ${viewWidth} ${viewHeight}`}
              preserveAspectRatio="xMidYMin meet"
            >
              <polyline
                points={routePolylinePoints}
                fill="none"
                stroke="#9A8BCB"
                strokeWidth="10"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="5 4"
              />
              {currentSegmentStart && currentSegmentEnd ? (
                <line
                  x1={((currentSegmentStart.x ?? 50) / 100) * viewWidth}
                  y1={((currentSegmentStart.y ?? 50) / 100) * viewHeight}
                  x2={((currentSegmentEnd.x ?? 50) / 100) * viewWidth}
                  y2={((currentSegmentEnd.y ?? 50) / 100) * viewHeight}
                  stroke="#f59e0b"
                  strokeWidth="14"
                  strokeLinecap="round"
                />
              ) : null}
            </svg>
          ) : null}

          <svg
            ref={svgRef}
            className={`absolute inset-0 h-full w-full overflow-visible ${
              destinationSelectionEnabled ? "cursor-crosshair" : ""
            }`}
            viewBox={`0 0 ${viewWidth} ${viewHeight}`}
            preserveAspectRatio="xMidYMin meet"
            onClick={handleMapSelect}
          >
            {pendingMapPick ? (
              <g
                transform={`translate(${(pendingMapPick.x / 100) * viewWidth} ${(pendingMapPick.y / 100) * viewHeight})`}
              >
                <circle r="18" fill="rgba(245, 158, 11, 0.20)" />
                <circle r="6" fill="#f59e0b" stroke="#ffffff" strokeWidth="3" />
              </g>
            ) : null}
            {displayNodes.map((node) => {
              const isCurrent = node.id === currentLocationId;
              const isDestination = node.id === destinationId;
              const isPendingDestination = node.id === pendingDestinationId;
              const isCurrentStepNode =
                node.id === currentSegment?.fromNodeId || node.id === currentSegment?.toNodeId;
              const x = ((node.x ?? 50) / 100) * viewWidth;
              const y = ((node.y ?? 50) / 100) * viewHeight;

              return (
                <g key={node.id} transform={`translate(${x} ${y})`}>
                  {isCurrent ? <circle r="28" fill="rgba(99, 102, 241, 0.16)" /> : null}
                  {isCurrentStepNode ? <circle r="34" fill="rgba(245, 158, 11, 0.18)" /> : null}
                  {isPendingDestination ? <circle r="38" fill="rgba(16, 185, 129, 0.22)" /> : null}
                  <path
                    d="M 0 -22 C 12 -22 22 -12 22 0 C 22 15.5 0 38 0 38 C 0 38 -22 15.5 -22 0 C -22 -12 -12 -22 0 -22 Z"
                    fill={
                      isPendingDestination
                        ? "#10b981"
                        : isCurrentStepNode
                          ? "#f59e0b"
                          : isDestination
                            ? "#7c83f6"
                            : "#6366f1"
                    }
                    stroke="#ffffff"
                    strokeWidth="3.5"
                  />
                  <circle r="8" cy="-5" fill="#ffffff" />
                  <text
                    x="0"
                    y="54"
                    textAnchor="middle"
                    fontSize="16"
                    fontWeight="700"
                    fill="#0f172a"
                    paintOrder="stroke"
                    stroke="#ffffff"
                    strokeWidth="4"
                  >
                    {node.name}
                  </text>
                </g>
              );
            })}
            {locatedMarker ? (
              <g
                transform={`translate(${(locatedMarker.x / 100) * viewWidth} ${(locatedMarker.y / 100) * viewHeight})`}
              >
                <circle r="70" fill="rgba(239, 68, 68, 0.16)" />
                <circle
                  r="46"
                  fill="rgba(239, 68, 68, 0.24)"
                  stroke="#ffffff"
                  strokeWidth="8"
                  vectorEffect="non-scaling-stroke"
                />
                <circle
                  r="24"
                  fill="#ef4444"
                  stroke="#111827"
                  strokeWidth="5"
                  vectorEffect="non-scaling-stroke"
                />
                <circle r="8" fill="#ffffff" />
                <line x1="-34" y1="0" x2="-14" y2="0" stroke="#111827" strokeWidth="5" strokeLinecap="round" />
                <line x1="14" y1="0" x2="34" y2="0" stroke="#111827" strokeWidth="5" strokeLinecap="round" />
                <line x1="0" y1="-34" x2="0" y2="-14" stroke="#111827" strokeWidth="5" strokeLinecap="round" />
                <line x1="0" y1="14" x2="0" y2="34" stroke="#111827" strokeWidth="5" strokeLinecap="round" />
                <text
                  x="0"
                  y="88"
                  textAnchor="middle"
                  fontSize="22"
                  fontWeight="800"
                  fill="#111827"
                  paintOrder="stroke"
                  stroke="#ffffff"
                  strokeWidth="7"
                >
                  {locatedMarker.usedDistanceProjection ? "You are here" : "Nearest point"}
                </text>
              </g>
            ) : null}
          </svg>
        </div>
      </div>
    </div>
  );
}
