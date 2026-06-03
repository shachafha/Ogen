import { Building2, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { FloorCard } from "../components/FloorCard";
import { useNavigate } from "react-router";
import { motion } from "motion/react";
import { QuickStartGuide } from "../components/QuickStartGuide";
import { useState, useEffect } from "react";
import { isAdminMode } from "../lib/admin";
import { setSelectedFloorId } from "../lib/floorSelection";
import { getBuildings, getFloorsByBuilding, useAvailableFloors } from "../lib/floors";

const ogenLogo = "/logo.png";

export function Home() {
  const navigate = useNavigate();
  const [showGuide, setShowGuide] = useState(false);
  const [selectedBuilding, setSelectedBuilding] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const { floors: availableFloors } = useAvailableFloors();

  useEffect(() => {
    const hasSeenGuide = localStorage.getItem("ogen_has_seen_guide");
    if (!hasSeenGuide) {
      setShowGuide(true);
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

  const handleCloseGuide = () => {
    localStorage.setItem("ogen_has_seen_guide", "true");
    setShowGuide(false);
  };

  const buildings = getBuildings(availableFloors);
  const floors = selectedBuilding ? getFloorsByBuilding(availableFloors, selectedBuilding) : [];

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50/50 via-white to-white pb-20">
      <div className="max-w-screen-sm mx-auto px-4">
        {/* Header */}
        <motion.header 
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          className="pt-8 pb-6"
        >
          <div className="flex items-center justify-center mb-6">
            <img src={ogenLogo} alt="Ogen" className="h-12 w-auto" />
          </div>
          <h1 className="text-3xl font-bold text-center mb-2">Where should we go?</h1>
          <p className="text-center text-muted-foreground">
            Choose a building, pick a floor, and Ogen will guide you from there.
          </p>
        </motion.header>

        {selectedBuilding ? (
          <button
            type="button"
            onClick={() => setSelectedBuilding(null)}
            className="mb-4 inline-flex items-center gap-2 text-sm font-semibold text-primary"
          >
            <ChevronLeft className="w-4 h-4" />
            Buildings
          </button>
        ) : null}

        <motion.div 
          key={selectedBuilding ?? "buildings"}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.1 }}
          className="space-y-4 mb-6"
        >
          {selectedBuilding
            ? floors.map((floor, index) => (
                <motion.div
                  key={floor.id}
                  initial={{ opacity: 0, y: 20 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: 0.1 + index * 0.05 }}
                >
                  <FloorCard
                    {...floor}
                    onClick={() => {
                      setSelectedFloorId(floor.id);
                      navigate(`/floor/${floor.id}`);
                    }}
                  />
                </motion.div>
              ))
            : buildings.map((building, index) => {
                const floorCount = availableFloors.filter((floor) => floor.buildingName === building).length;
                return (
                  <motion.button
                    key={building}
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.1 + index * 0.05 }}
                    whileTap={{ scale: 0.97 }}
                    onClick={() => setSelectedBuilding(building)}
                    className="w-full bg-white border border-border rounded-2xl p-5 shadow-sm hover:shadow-md transition-all text-left"
                  >
                    <div className="flex items-center gap-4">
                      <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-indigo-100 to-blue-100 flex items-center justify-center">
                        <Building2 className="w-7 h-7 text-primary" />
                      </div>
                      <div className="flex-1">
                        <h2 className="text-xl font-semibold">{building}</h2>
                        <p className="text-sm text-muted-foreground">
                          {floorCount === 1 ? "1 floor available" : `${floorCount} floors available`}
                        </p>
                      </div>
                      <ChevronRight className="w-5 h-5 text-muted-foreground" />
                    </div>
                  </motion.button>
                );
              })}
        </motion.div>

        {isAdmin ? (
          <motion.button
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ delay: 0.3 }}
            whileTap={{ scale: 0.95 }}
            onClick={() => navigate("/create-floor")}
            className="w-full bg-primary text-primary-foreground rounded-2xl p-6 flex items-center justify-center gap-3 shadow-lg hover:shadow-xl transition-all"
          >
            <Plus className="w-6 h-6" />
            <span className="text-lg font-semibold">Add a Floor</span>
          </motion.button>
        ) : null}
      </div>

      <QuickStartGuide isOpen={showGuide} onClose={handleCloseGuide} />
    </div>
  );
}
