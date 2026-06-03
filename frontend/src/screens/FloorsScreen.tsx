import { useEffect, useMemo, useState } from "react";
import { Button } from "../components/Button";
import { FloorCard } from "../components/FloorCard";
import { FloorMap } from "../components/FloorMap";
import type { FloorMapData } from "../types";
import { motion } from "motion/react";
import { ChevronLeft, MapPin, Navigation, Plus } from "lucide-react";

interface FloorsScreenProps {
  floors: FloorMapData[];
  selectedFloor: FloorMapData;
  showDetail: boolean;
  isAdmin: boolean;
  onSelectFloor: (floorId: string) => void;
  onUpdateFloor: (floor: FloorMapData) => void;
  onBackToFloors: () => void;
  onOpenLocate: () => void;
  onOpenNavigate: () => void;
  onCreateFloor: () => void;
}

export function FloorsScreen({
  floors,
  selectedFloor,
  showDetail,
  isAdmin,
  onSelectFloor,
  onUpdateFloor,
  onBackToFloors,
  onOpenLocate,
  onOpenNavigate,
  onCreateFloor
}: FloorsScreenProps) {
  const [draftNodeMode, setDraftNodeMode] = useState(false);
  const [selectedPointId, setSelectedPointId] = useState<string | null>(null);

  const selectedPoint = useMemo(
    () => selectedFloor.nodes.find((node) => node.id === selectedPointId),
    [selectedFloor.nodes, selectedPointId]
  );

  useEffect(() => {
    setDraftNodeMode(false);
    setSelectedPointId(null);
  }, [selectedFloor.id, isAdmin]);

  function nextPointId() {
    const highest = selectedFloor.nodes.reduce((max, node) => {
      const value = Number(node.id.replace("node_", ""));
      return Number.isFinite(value) ? Math.max(max, value) : max;
    }, 0);
    return `node_${highest + 1}`;
  }

  function addGuidePoint(point: { x: number; y: number }) {
    if (!draftNodeMode || !isAdmin) return;
    const id = nextPointId();
    onUpdateFloor({
      ...selectedFloor,
      nodeCount: selectedFloor.nodes.length + 1,
      nodes: [
        ...selectedFloor.nodes,
        {
          id,
          label: id.replace("node_", "Point "),
          x: Math.round(point.x * 10) / 10,
          y: Math.round(point.y * 10) / 10,
          level: selectedFloor.nodes[0]?.level ?? selectedFloor.building
        }
      ]
    });
    setSelectedPointId(id);
  }

  function deleteSelectedPoint() {
    if (!selectedPointId || !isAdmin) return;
    const nextNodes = selectedFloor.nodes.filter((node) => node.id !== selectedPointId);
    onUpdateFloor({
      ...selectedFloor,
      nodeCount: nextNodes.length,
      nodes: nextNodes,
      edges: selectedFloor.edges.filter((edge) => edge.from !== selectedPointId && edge.to !== selectedPointId)
    });
    setSelectedPointId(null);
  }

  if (showDetail) {
    return (
      <div className="screen floor-detail-screen">
        <header className="flow-header">
          <button type="button" onClick={onBackToFloors} aria-label="Back to floors">
            <ChevronLeft size={24} />
          </button>
          <div>
            <h1>{selectedFloor.name}</h1>
            <p>{selectedFloor.building}</p>
          </div>
          <span aria-hidden="true" />
        </header>

        <motion.section
          className="floor-detail-map"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
        >
          <FloorMap
            floor={selectedFloor}
            selectedNodeId={selectedPointId ?? undefined}
            editing={draftNodeMode && isAdmin}
            hintLabel={draftNodeMode && isAdmin ? "Tap map to add" : null}
            onMapClick={addGuidePoint}
            onNodeSelect={draftNodeMode && isAdmin ? setSelectedPointId : undefined}
          />
        </motion.section>

        {draftNodeMode && isAdmin ? (
          <section className="edit-panel">
            <div>
              <strong>{selectedPoint ? selectedPoint.label : "Add or select a guide point"}</strong>
              <p>
                Tap empty map space to add a point. Tap an existing point to select it.
              </p>
            </div>
            <Button variant="danger" disabled={!selectedPoint} onClick={deleteSelectedPoint} fullWidth>
              Delete selected point
            </Button>
          </section>
        ) : null}

        <div className="floor-detail-actions">
          <motion.button type="button" whileTap={{ scale: 0.97 }} onClick={onOpenLocate}>
            <MapPin size={24} />
            <span>Find my location</span>
          </motion.button>
          <motion.button type="button" whileTap={{ scale: 0.97 }} onClick={onOpenNavigate}>
            <Navigation size={24} />
            <span>Start navigation</span>
          </motion.button>
        </div>

        {isAdmin ? (
          <section className="action-card">
          <strong>This place is ready</strong>
          <p>
            Ogen will use fixed guide points behind the scenes. Nearby room names may appear only as helpful hints.
          </p>
          <Button variant="secondary" onClick={() => setDraftNodeMode((value) => !value)} fullWidth>
            {draftNodeMode ? "Finish editing" : "Edit guide points"}
          </Button>
          </section>
        ) : null}
      </div>
    );
  }

  return (
    <div className="screen">
      <motion.header
        className="home-hero"
        initial={{ opacity: 0, y: -16 }}
        animate={{ opacity: 1, y: 0 }}
      >
        <img src="/logo.png" alt="Ogen" />
        <h1>Where are you going?</h1>
        <p>Choose a place, find where you are, and get clear guidance from there.</p>
      </motion.header>

      <section className="section-block" aria-labelledby="saved-places-title">
        <div className="section-title">
          <h2 id="saved-places-title">Your places</h2>
          <span>{floors.length} saved</span>
        </div>
        <div className="floor-list">
          {floors.map((floor, index) => (
            <motion.div
              key={floor.id}
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.06 * index }}
            >
              <FloorCard
                floor={floor}
                selected={floor.id === selectedFloor.id}
                onSelect={() => onSelectFloor(floor.id)}
              />
            </motion.div>
          ))}
        </div>
      </section>

      {isAdmin ? (
        <motion.button
          className="create-floor-cta"
          type="button"
          whileTap={{ scale: 0.97 }}
          onClick={onCreateFloor}
        >
          <Plus size={24} />
          <span>Add a place</span>
        </motion.button>
      ) : null}
    </div>
  );
}
