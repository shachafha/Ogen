import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Building2, ChevronLeft, Search, MapPin, Navigation } from "lucide-react";
import { motion } from "motion/react";
import { getSelectedFloorId, setSelectedFloorId } from "../lib/floorSelection";
import { getBuildings, getFloorById, getFloorsByBuilding, useAvailableFloors } from "../lib/floors";
import { useFloorGraph } from "../hooks/useFloorGraph";

export function NavigationSetup() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [searchQuery, setSearchQuery] = useState("");
  const [unknownLocation, setUnknownLocation] = useState(false);
  const [selectedBuilding, setSelectedBuilding] = useState<string | null>(null);
  const { floors } = useAvailableFloors();

  const activeFloorId = searchParams.get("floorId") || getSelectedFloorId();
  const activeFloor = activeFloorId ? getFloorById(floors, activeFloorId) : undefined;
  const { graph } = useFloorGraph(activeFloor?.id);
  const buildings = getBuildings(floors);
  const floorsForBuilding = selectedBuilding ? getFloorsByBuilding(floors, selectedBuilding) : [];
  const activeNodes =
    graph && Object.keys(graph.nodes).length
      ? Object.values(graph.nodes)
          .sort((a, b) => (a.location ?? 0) - (b.location ?? 0))
          .map((node, index) => ({
            id: node.id,
            name: `Point ${index + 1}`,
            building: activeFloor?.buildingName,
            floor: activeFloor?.levelLabel,
          }))
      : activeFloor?.nodes ?? [];

  const filteredNodes = activeNodes.filter(node =>
    node.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const handleNodeSelect = (nodeId: string) => {
    if (unknownLocation) {
      navigate(`/localize?floorId=${activeFloor?.id ?? ""}`);
    } else {
      navigate(`/navigate/${nodeId}?floorId=${activeFloor?.id ?? ""}`);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50/50 via-white to-white pb-20">
      <div className="max-w-screen-sm mx-auto">
        {/* Header */}
        <header className="px-4 py-4 flex items-center border-b border-border bg-white sticky top-0 z-10">
          <button
            onClick={() => navigate(-1)}
            className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
            aria-label="Back"
          >
            <ChevronLeft className="w-6 h-6" />
          </button>
          <h1 className="flex-1 text-xl font-semibold text-center">Where to?</h1>
          <div className="w-10" />
        </header>

        <div className="p-4 space-y-4">
          {!activeFloor ? (
            <div className="space-y-4">
              <div className="bg-white border border-border rounded-2xl p-5">
                <h2 className="text-xl font-semibold mb-2">Choose a floor first</h2>
                <p className="text-sm text-muted-foreground">
                  Pick the building and floor you are on, then choose your destination.
                </p>
              </div>

              {selectedBuilding ? (
                <button
                  type="button"
                  onClick={() => setSelectedBuilding(null)}
                  className="inline-flex items-center gap-2 text-sm font-semibold text-primary"
                >
                  <ChevronLeft className="w-4 h-4" />
                  Buildings
                </button>
              ) : null}

              {selectedBuilding
                ? floorsForBuilding.map((floor, index) => (
                    <motion.button
                      key={floor.id}
                      initial={{ opacity: 0, y: 20 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: index * 0.04 }}
                      whileTap={{ scale: 0.97 }}
                      onClick={() => {
                        setSelectedFloorId(floor.id);
                        navigate(`/navigate?floorId=${floor.id}`);
                      }}
                      className="w-full p-4 bg-white border border-border rounded-xl hover:border-primary hover:bg-accent transition-all text-left"
                    >
                      <p className="font-semibold">{floor.name}</p>
                      <p className="text-sm text-muted-foreground">{floor.levelLabel}</p>
                    </motion.button>
                  ))
                : buildings.map((building, index) => (
                    <motion.button
                      key={building}
                      initial={{ opacity: 0, y: 20 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: index * 0.04 }}
                      whileTap={{ scale: 0.97 }}
                      onClick={() => setSelectedBuilding(building)}
                      className="w-full p-4 bg-white border border-border rounded-xl hover:border-primary hover:bg-accent transition-all text-left"
                    >
                      <div className="flex items-center gap-3">
                        <Building2 className="w-5 h-5 text-primary" />
                        <p className="font-semibold">{building}</p>
                      </div>
                    </motion.button>
                  ))}
            </div>
          ) : (
            <>
          <div className="bg-white border border-border rounded-2xl p-4">
            <p className="text-sm text-muted-foreground">Navigating on</p>
            <p className="font-semibold">{activeFloor.buildingName} · {activeFloor.levelLabel}</p>
          </div>

          {/* Search Bar */}
          <div className="relative">
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search a destination"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-12 pr-4 py-4 bg-white border border-border rounded-2xl focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary transition-all"
            />
          </div>

          {/* Unknown Location Toggle */}
          <motion.button
            whileTap={{ scale: 0.98 }}
            onClick={() => setUnknownLocation(!unknownLocation)}
            className={`w-full p-4 rounded-2xl border-2 transition-all ${
              unknownLocation
                ? "bg-amber-50 border-amber-500 text-amber-900"
                : "bg-white border-border text-foreground hover:bg-accent"
            }`}
          >
            <div className="flex items-center gap-3">
              <div className={`w-5 h-5 rounded border-2 flex items-center justify-center ${
                unknownLocation ? "bg-amber-500 border-amber-500" : "border-muted-foreground"
              }`}>
                {unknownLocation && <div className="w-2 h-2 bg-white rounded-full" />}
              </div>
              <div className="flex-1 text-left">
                <p className="font-semibold">I don't know where I am</p>
                <p className="text-sm opacity-80">Take a photo first, then start the route.</p>
              </div>
            </div>
          </motion.button>

          {/* Node List */}
          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-muted-foreground px-2">
              Places
            </h2>
            
            {filteredNodes.length === 0 ? (
              <div className="text-center py-12 text-muted-foreground">
                <MapPin className="w-12 h-12 mx-auto mb-3 opacity-30" />
                <p>No destinations found</p>
              </div>
            ) : (
              <div className="space-y-2">
                {filteredNodes.map((node, index) => (
                  <motion.button
                    key={node.id}
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: index * 0.03 }}
                    whileTap={{ scale: 0.98 }}
                    onClick={() => handleNodeSelect(node.id)}
                    className="w-full p-4 bg-white border border-border rounded-xl hover:border-primary hover:bg-accent transition-all text-left group"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex-1">
                        <p className="font-semibold text-lg group-hover:text-primary transition-colors">
                          {node.name}
                        </p>
                        <div className="flex items-center gap-2 mt-1">
                          <span className="text-xs text-muted-foreground">
                            {[node.building, node.floor].filter(Boolean).join(" · ")}
                          </span>
                        </div>
                      </div>
                      <Navigation className="w-5 h-5 text-muted-foreground group-hover:text-primary transition-colors" />
                    </div>
                  </motion.button>
                ))}
              </div>
            )}
          </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
