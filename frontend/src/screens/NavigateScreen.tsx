import { useMemo, useState } from "react";
import { Button } from "../components/Button";
import { CameraCard } from "../components/CameraCard";
import { FloorMap } from "../components/FloorMap";
import { LoadingOverlay } from "../components/LoadingOverlay";
import { NavigationStepCard } from "../components/NavigationStepCard";
import { NodePicker } from "../components/NodePicker";
import { StepList } from "../components/StepList";
import type { FloorMapData, LocalizationResult, RoutePlan } from "../types";
import { nodeDisplayLabel } from "../lib/format";
import { MapPin, Navigation, Search, Volume2 } from "lucide-react";
import { motion } from "motion/react";

interface NavigateScreenProps {
  floor: FloorMapData;
  localization: LocalizationResult | null;
  route: RoutePlan | null;
  onKnownRoute: () => void;
  onUnknownRoute: () => void;
}

export function NavigateScreen({
  floor,
  localization,
  route,
  onKnownRoute,
  onUnknownRoute
}: NavigateScreenProps) {
  const [mode, setMode] = useState<"known" | "unknown" | "live">("known");
  const [startNode, setStartNode] = useState(localization?.nodeId ?? floor.nodes[0].id);
  const [destinationNode, setDestinationNode] = useState(floor.nodes[3]?.id ?? floor.nodes[0].id);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(false);

  const liveStep = route?.steps[0];
  const filteredNodes = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) return floor.nodes;
    return floor.nodes.filter((node) => {
      return (
        node.id.toLowerCase().includes(query) ||
        node.label.toLowerCase().includes(query) ||
        node.landmarkHint?.toLowerCase().includes(query)
      );
    });
  }, [floor.nodes, searchQuery]);

  function computeKnownRoute() {
    setLoading(true);
    window.setTimeout(() => {
      onKnownRoute();
      setLoading(false);
    }, 700);
  }

  function computeUnknownRoute() {
    setLoading(true);
    window.setTimeout(() => {
      onUnknownRoute();
      setLoading(false);
    }, 1100);
  }

  return (
    <div className="screen navigate-screen">
      <header className="screen-intro screen-intro--split navigate-header">
        <div>
          <p className="eyebrow">Guide me</p>
          <h1>{mode === "live" ? "Live guidance" : "Navigate to"}</h1>
          <p>{mode === "live" ? "Follow one large instruction at a time." : "Choose where you want to go. If you are not sure where you are, take a photo first."}</p>
        </div>
        <button className="voice-toggle" type="button" aria-pressed="false" aria-label="Toggle voice guidance">
          <Volume2 size={18} aria-hidden="true" />
          <span>Voice</span>
        </button>
      </header>

      {mode !== "live" ? (
        <section className="route-setup-panel" aria-label="Route setup">
          <div className="search-field">
            <Search size={20} aria-hidden="true" />
            <input
              type="search"
              placeholder="Search a destination or nearby hint"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
            />
          </div>

          <motion.button
            type="button"
            className={mode === "unknown" ? "unknown-toggle is-active" : "unknown-toggle"}
            whileTap={{ scale: 0.98 }}
            onClick={() => setMode(mode === "unknown" ? "known" : "unknown")}
            aria-pressed={mode === "unknown"}
          >
            <span className="unknown-toggle__mark">
              <MapPin size={18} aria-hidden="true" />
            </span>
            <span>
              <strong>I don’t know my location</strong>
              <small>Take a photo first, then Ogen will start the route from there.</small>
            </span>
          </motion.button>

          {mode === "known" ? (
            <NodePicker floor={floor} label="Where are you starting?" value={startNode} onChange={setStartNode} />
          ) : (
            <CameraCard
              title="Start from an unknown location"
              description="Capture your surroundings. Ogen will find your position, then build the route."
              onAction={computeUnknownRoute}
            />
          )}

          <div className="destination-list" aria-label="Places to go">
            <div className="section-title">
              <h2>Places to go</h2>
              <span>{filteredNodes.length} options</span>
            </div>
            {filteredNodes.length === 0 ? (
              <div className="empty-state">
                <MapPin size={42} aria-hidden="true" />
                <p>No matching places found.</p>
              </div>
            ) : (
              filteredNodes.map((node, index) => (
                <motion.button
                  key={node.id}
                  className={node.id === destinationNode ? "destination-row is-selected" : "destination-row"}
                  type="button"
                  initial={{ opacity: 0, y: 14 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: index * 0.025 }}
                  whileTap={{ scale: 0.98 }}
                  onClick={() => setDestinationNode(node.id)}
                >
                  <span>
                    <strong>{nodeDisplayLabel(node)}</strong>
                    <small>{node.landmarkHint ? `Nearby: ${node.landmarkHint}` : floor.name}</small>
                  </span>
                  <Navigation size={20} aria-hidden="true" />
                </motion.button>
              ))
            )}
          </div>

          <Button fullWidth onClick={mode === "unknown" ? computeUnknownRoute : computeKnownRoute}>
            {mode === "unknown" ? "Find me and navigate" : "Start navigation"}
          </Button>
        </section>
      ) : null}

      {mode === "live" ? (
        <section className="live-mode-stack">
          {liveStep ? (
            <NavigationStepCard step={liveStep} currentStep={1} totalSteps={route?.steps.length ?? 1} />
          ) : (
            <section className="live-card" aria-live="polite">
              <p className="eyebrow">Next step</p>
              <h2>Start a route first</h2>
              <p>Live guidance will appear here with large, readable instructions.</p>
            </section>
          )}
          <div className="live-actions">
            <Button fullWidth disabled={!liveStep}>
              Repeat
            </Button>
            <Button fullWidth variant="secondary" disabled={!liveStep}>
              Next step
            </Button>
          </div>
        </section>
      ) : null}

      {route && mode !== "live" ? (
        <button className="enter-live-button" type="button" onClick={() => setMode("live")}>
          <Navigation size={22} aria-hidden="true" />
          <span>Enter live guidance</span>
        </button>
      ) : null}

      <section className="map-result-card">
        <div className="section-title">
          <h2>{route ? "Your route" : "Selected place"}</h2>
          <span>{route?.summary ?? floor.name}</span>
        </div>
        <FloorMap floor={floor} currentNodeId={localization?.nodeId ?? startNode} selectedNodeId={destinationNode} route={route} />
      </section>

      {route ? (
        <section className="instructions-card">
          <div className="section-title">
            <h2>Step-by-step</h2>
            <span>{route.steps.length} steps</span>
          </div>
          <StepList route={route} large={mode === "live"} />
        </section>
      ) : null}

      <LoadingOverlay active={loading} label={mode === "unknown" ? "Finding you and building the route…" : "Building your route…"} />
    </div>
  );
}
