import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router";
import { MapPin, Navigation, ChevronLeft, Pencil } from "lucide-react";
import { motion } from "motion/react";
import { isAdminMode } from "../lib/admin";
import { setSelectedFloorId } from "../lib/floorSelection";
import { getFloorById, useAvailableFloors } from "../lib/floors";
import { useFloorRooms } from "../hooks/useFloorRooms";
import { useFloorGraph } from "../hooks/useFloorGraph";
import { RoomLayer } from "../components/RoomLayer";

export function FloorView() {
  const { floorId } = useParams();
  const navigate = useNavigate();
  const [isAdmin, setIsAdmin] = useState(false);
  const { floors } = useAvailableFloors();

  const floor = getFloorById(floors, floorId || "");
  const { roomsData } = useFloorRooms(floor?.id);
  const { graph } = useFloorGraph(floor?.id);
  const displayNodes =
    graph && Object.keys(graph.nodes).length
      ? Object.values(graph.nodes)
          .sort((a, b) => (a.location ?? 0) - (b.location ?? 0))
          .map((node, index) => ({
            id: node.id,
            name: `Point ${index + 1}`,
            x: node.x,
            y: node.y,
          }))
      : floor?.nodes ?? [];
  const currentLocation = displayNodes[0]?.id ?? null;

  useEffect(() => {
    if (floorId) {
      setSelectedFloorId(floorId);
    }

    const syncAdmin = () => setIsAdmin(isAdminMode());
    syncAdmin();
    window.addEventListener("ogen_admin_changed", syncAdmin);
    window.addEventListener("storage", syncAdmin);
    return () => {
      window.removeEventListener("ogen_admin_changed", syncAdmin);
      window.removeEventListener("storage", syncAdmin);
    };
  }, []);

  useEffect(() => {
    if (!floorId || floor) return;
    navigate("/");
  }, [floor, floorId, navigate]);

  if (!floor) {
    return null;
  }

  const mockNodes = displayNodes;
  const viewWidth = roomsData?.image.width ?? 100;
  const viewHeight = roomsData?.image.height ?? 100;

  return (
    <div className="min-h-screen bg-white pb-20">
      {/* Header */}
      <header className="bg-white border-b border-border sticky top-0 z-10">
        <div className="max-w-screen-sm mx-auto px-4 py-4 flex items-center">
          <button
            onClick={() => navigate("/")}
            className="p-2 -ml-2 rounded-full hover:bg-accent transition-colors"
            aria-label="Back"
          >
            <ChevronLeft className="w-6 h-6" />
          </button>
          <div className="flex-1 text-center">
            <h1 className="text-xl font-semibold">{floor.name}</h1>
            <p className="text-sm text-muted-foreground">
              {floor.buildingName} · {floor.levelLabel}
            </p>
          </div>
          <div className="w-10" /> {/* Spacer for centering */}
        </div>
      </header>

      {/* Map View */}
      <div className="max-w-screen-sm mx-auto">
        <div className="relative w-full aspect-square bg-gradient-to-br from-gray-50 to-gray-100 border-b border-border">
          {floor.imageUrl ? (
            <img src={floor.imageUrl} alt={floor.name} className="absolute inset-0 h-full w-full object-contain opacity-90" />
          ) : null}
          {/* Grid background */}
          <div className="absolute inset-0 opacity-30">
            <svg className="w-full h-full">
              <defs>
                <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
                  <path d="M 40 0 L 0 0 0 40" fill="none" stroke="gray" strokeWidth="0.5"/>
                </pattern>
              </defs>
              <rect width="100%" height="100%" fill="url(#grid)" />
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

          <svg
            className="absolute inset-0 h-full w-full overflow-visible"
            viewBox={`0 0 ${viewWidth} ${viewHeight}`}
            preserveAspectRatio="xMidYMid meet"
          >
            {mockNodes.map((node) => {
              const isCurrentLocation = node.id === currentLocation;
              const x = ((node.x ?? 50) / 100) * viewWidth;
              const y = ((node.y ?? 50) / 100) * viewHeight;

              return (
                <g key={node.id} transform={`translate(${x} ${y})`}>
                  {isCurrentLocation ? <circle r="28" fill="rgba(99, 102, 241, 0.16)" /> : null}
                  <path
                    d="M 0 -22 C 12 -22 22 -12 22 0 C 22 15.5 0 38 0 38 C 0 38 -22 15.5 -22 0 C -22 -12 -12 -22 0 -22 Z"
                    fill="#6366f1"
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
                    fill="#334155"
                    paintOrder="stroke"
                    stroke="#ffffff"
                    strokeWidth="4"
                  >
                    {node.name}
                  </text>
                </g>
              );
            })}
          </svg>

          {/* Path lines (connecting nodes) */}
          <svg className="absolute inset-0 pointer-events-none" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid meet">
            <line x1="20%" y1="30%" x2="50%" y2="30%" stroke="#6366f1" strokeWidth="2" strokeDasharray="5,5" opacity="0.3" />
            <line x1="20%" y1="30%" x2="20%" y2="60%" stroke="#6366f1" strokeWidth="2" strokeDasharray="5,5" opacity="0.3" />
            <line x1="50%" y1="30%" x2="50%" y2="60%" stroke="#6366f1" strokeWidth="2" strokeDasharray="5,5" opacity="0.3" />
            <line x1="50%" y1="30%" x2="80%" y2="45%" stroke="#6366f1" strokeWidth="2" strokeDasharray="5,5" opacity="0.3" />
            <line x1="50%" y1="60%" x2="65%" y2="75%" stroke="#6366f1" strokeWidth="2" strokeDasharray="5,5" opacity="0.3" />
          </svg>
        </div>

        {/* Action Buttons */}
        <div className="p-4 space-y-3">
          <motion.button
            whileTap={{ scale: 0.97 }}
            onClick={() => navigate("/localize")}
            className="w-full bg-white border-2 border-primary text-primary rounded-2xl p-5 flex items-center justify-center gap-3 shadow-sm hover:shadow-md transition-all"
          >
            <MapPin className="w-6 h-6" />
            <span className="text-lg font-semibold">Find My Location</span>
          </motion.button>

          <motion.button
            whileTap={{ scale: 0.97 }}
            onClick={() => navigate(`/navigate?floorId=${floor.id}`)}
            className="w-full bg-primary text-primary-foreground rounded-2xl p-5 flex items-center justify-center gap-3 shadow-lg hover:shadow-xl transition-all"
          >
            <Navigation className="w-6 h-6" />
            <span className="text-lg font-semibold">Start Navigation</span>
          </motion.button>

          {isAdmin ? (
            <motion.button
              whileTap={{ scale: 0.97 }}
              onClick={() => navigate(`/edit-floor/${floor.id}`)}
              className="w-full bg-white border-2 border-border text-foreground rounded-2xl p-5 flex items-center justify-center gap-3 shadow-sm hover:shadow-md transition-all"
            >
              <Pencil className="w-5 h-5" />
              <span className="text-lg font-semibold">Manage this Floor</span>
            </motion.button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
