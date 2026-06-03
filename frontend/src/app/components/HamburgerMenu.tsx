import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Building2, ChevronDown, Menu, Pencil, Search, Settings, Trash2, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { isAdminMode } from "../lib/admin";
import { setSelectedFloorId } from "../lib/floorSelection";
import { getBuildings, getFloorsByBuilding, useAvailableFloors } from "../lib/floors";
import { deleteFloor } from "../lib/api";

interface HamburgerMenuProps {
  selectedFloorId?: string | null;
  onSelectFloor?: (floorId: string) => void;
}

export function HamburgerMenu({ selectedFloorId, onSelectFloor }: HamburgerMenuProps) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [openBuilding, setOpenBuilding] = useState<string | null>(null);
  const [buildingSearch, setBuildingSearch] = useState("");
  const [isAdmin, setIsAdmin] = useState(false);
  const [deletingFloorId, setDeletingFloorId] = useState<string | null>(null);
  const { floors } = useAvailableFloors();

  const buildings = getBuildings(floors);
  const filteredBuildings = buildings.filter((building) =>
    building.toLowerCase().includes(buildingSearch.trim().toLowerCase()),
  );

  useEffect(() => {
    const syncAdmin = () => setIsAdmin(isAdminMode());
    syncAdmin();
    window.addEventListener("ogen_admin_changed", syncAdmin);
    window.addEventListener("storage", syncAdmin);
    return () => {
      window.removeEventListener("ogen_admin_changed", syncAdmin);
      window.removeEventListener("storage", syncAdmin);
    };
  }, []);

  const chooseFloor = (floorId: string) => {
    setSelectedFloorId(floorId);
    onSelectFloor?.(floorId);
    setOpen(false);
    navigate("/");
  };

  const removeFloor = async (floorId: string) => {
    const confirmed = window.confirm("Delete this floor and all of its saved mapping data?");
    if (!confirmed) return;

    setDeletingFloorId(floorId);
    try {
      await deleteFloor(floorId);
      if (selectedFloorId === floorId) {
        window.localStorage.removeItem("ogen_selected_floor_id");
      }
      window.dispatchEvent(new Event("ogen_floors_changed"));
      setOpen(false);
      navigate("/");
    } finally {
      setDeletingFloorId(null);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed left-4 top-4 z-40 rounded-2xl bg-card p-3 text-foreground shadow-lg ring-1 ring-border backdrop-blur"
        aria-label="Open menu"
      >
        <Menu className="h-6 w-6" />
      </button>

      <AnimatePresence>
        {open ? (
          <>
            <motion.button
              type="button"
              aria-label="Close menu"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setOpen(false)}
              className="fixed inset-0 z-40 bg-primary/15"
            />
            <motion.aside
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", damping: 28, stiffness: 260 }}
              className="fixed bottom-0 left-0 top-0 z-50 flex w-[86vw] max-w-sm flex-col bg-card shadow-2xl"
            >
              <div className="flex items-center justify-between border-b border-border p-4">
                <div>
                  <img src="/logo.png" alt="Ogen" className="h-14 w-auto" />
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="rounded-full p-2 hover:bg-accent"
                  aria-label="Close menu"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-4">
                <div className="relative mb-4">
                  <Search className="absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground" />
                  <input
                    type="search"
                    value={buildingSearch}
                    onChange={(event) => setBuildingSearch(event.target.value)}
                    placeholder="Search buildings"
                    className="w-full rounded-2xl border border-border bg-background py-3 pl-12 pr-4 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
                  />
                </div>

                <div className="space-y-3">
                  {filteredBuildings.map((building) => {
                    const expanded = openBuilding === building;
                    const floorsForBuilding = getFloorsByBuilding(floors, building);
                    return (
                      <section key={building} className="rounded-2xl border border-border bg-card">
                        <button
                          type="button"
                          onClick={() => setOpenBuilding(expanded ? null : building)}
                          className="flex w-full items-center gap-3 p-4 text-left"
                        >
                          <Building2 className="h-5 w-5 text-primary" />
                          <span className="flex-1 font-semibold">{building}</span>
                          <ChevronDown className={`h-5 w-5 transition-transform ${expanded ? "rotate-180" : ""}`} />
                        </button>

                        {expanded ? (
                          <div className="border-t border-border p-2">
                            {floorsForBuilding.map((floor) => (
                              <div key={floor.id} className="flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => chooseFloor(floor.id)}
                                  className={`flex-1 rounded-xl px-3 py-3 text-left transition-colors ${
                                    selectedFloorId === floor.id ? "bg-primary text-primary-foreground" : "hover:bg-accent"
                                  }`}
                                >
                                  <p className="font-semibold">{floor.name}</p>
                                  <p className={`text-sm ${selectedFloorId === floor.id ? "text-primary-foreground" : "text-muted-foreground"}`}>
                                    {floor.levelLabel}
                                  </p>
                                </button>
                                {isAdmin ? (
                                  <>
                                    <Link
                                      to={`/edit-floor/${floor.id}`}
                                      onClick={() => setOpen(false)}
                                      className="rounded-xl p-3 text-primary hover:bg-accent"
                                      aria-label={`Edit ${floor.name}`}
                                    >
                                      <Pencil className="h-5 w-5" />
                                    </Link>
                                    <button
                                      type="button"
                                      onClick={() => removeFloor(floor.id)}
                                      disabled={deletingFloorId === floor.id}
                                      className="rounded-xl p-3 text-primary hover:bg-accent disabled:opacity-50"
                                      aria-label={`Delete ${floor.name}`}
                                    >
                                      <Trash2 className="h-5 w-5" />
                                    </button>
                                  </>
                                ) : null}
                              </div>
                            ))}
                          </div>
                        ) : null}
                      </section>
                    );
                  })}
                  {filteredBuildings.length === 0 ? (
                    <div className="rounded-2xl border border-border bg-card p-6 text-center text-sm text-muted-foreground">
                      No buildings found.
                    </div>
                  ) : null}
                </div>
              </div>

              <div className="border-t border-border p-4">
                {isAdmin ? (
                  <Link
                    to="/create-floor"
                    onClick={() => setOpen(false)}
                    className="mb-3 flex w-full items-center justify-center rounded-2xl bg-primary p-4 font-semibold text-primary-foreground shadow-lg"
                  >
                    Add a Floor
                  </Link>
                ) : null}
                <Link
                  to="/settings"
                  onClick={() => setOpen(false)}
                  className="flex w-full items-center justify-center gap-2 rounded-2xl border border-border bg-card p-4 font-semibold"
                >
                  <Settings className="h-5 w-5" />
                  Settings
                </Link>
              </div>
            </motion.aside>
          </>
        ) : null}
      </AnimatePresence>
    </>
  );
}
