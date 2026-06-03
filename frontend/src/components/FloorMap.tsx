import type { FloorMapData, RoutePlan } from "../types";
import { nodeAccessibleLabel, nodeDisplayLabel } from "../lib/format";

interface FloorMapProps {
  floor: FloorMapData;
  currentNodeId?: string;
  selectedNodeId?: string;
  route?: RoutePlan | null;
  compact?: boolean;
  editing?: boolean;
  hintLabel?: string | null;
  onMapClick?: (point: { x: number; y: number }) => void;
  onNodeSelect?: (nodeId: string) => void;
}

export function FloorMap({
  floor,
  currentNodeId,
  selectedNodeId,
  route,
  compact = false,
  editing = false,
  hintLabel = null,
  onMapClick,
  onNodeSelect
}: FloorMapProps) {
  const nodeById = new Map(floor.nodes.map((node) => [node.id, node]));
  const routePath = route?.path ?? [];
  const routeEdges = new Set(routePath.slice(0, -1).map((nodeId, index) => `${nodeId}:${routePath[index + 1]}`));

  function handleMapClick(event: React.MouseEvent<HTMLDivElement>) {
    if (!editing || !onMapClick) return;
    const rect = event.currentTarget.getBoundingClientRect();
    onMapClick({
      x: ((event.clientX - rect.left) / rect.width) * 100,
      y: ((event.clientY - rect.top) / rect.height) * 100
    });
  }

  return (
    <div
      className={`floor-map ${compact ? "floor-map--compact" : ""} ${editing ? "is-editing" : ""}`}
      aria-label={`${floor.name} map`}
      onClick={handleMapClick}
    >
      <div className="floor-map__grid" aria-hidden="true" />
      <svg className="floor-map__edges" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {floor.edges.map((edge) => {
          const start = nodeById.get(edge.from);
          const end = nodeById.get(edge.to);
          if (!start || !end) return null;
          const isRoute = routeEdges.has(`${edge.from}:${edge.to}`) || routeEdges.has(`${edge.to}:${edge.from}`);
          return (
            <line
              key={`${edge.from}-${edge.to}`}
              x1={start.x}
              y1={start.y}
              x2={end.x}
              y2={end.y}
              className={isRoute ? "floor-map__edge is-route" : "floor-map__edge"}
            />
          );
        })}
      </svg>
      {floor.nodes.map((node) => {
        const isCurrent = node.id === currentNodeId;
        const isSelected = node.id === selectedNodeId;
        const isRouteNode = routePath.includes(node.id);
        return (
          <button
            key={node.id}
            type="button"
            className={`map-node ${isCurrent ? "is-current" : ""} ${isSelected ? "is-selected" : ""} ${
              isRouteNode ? "is-route" : ""
            }`}
            style={{ left: `${node.x}%`, top: `${node.y}%` }}
            onClick={(event) => {
              event.stopPropagation();
              onNodeSelect?.(node.id);
            }}
            aria-label={`${nodeAccessibleLabel(node)}${isCurrent ? ", current location" : ""}`}
          >
            <span className="map-node__dot" />
            {!compact ? <span className="map-node__label">{nodeDisplayLabel(node)}</span> : null}
          </button>
        );
      })}
      {hintLabel ? <div className="map-zoom-pill">{hintLabel}</div> : null}
    </div>
  );
}
