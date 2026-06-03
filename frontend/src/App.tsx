import { useEffect, useMemo, useState } from "react";
import { AppShell } from "./components/AppShell";
import { QuickStartGuide } from "./components/QuickStartGuide";
import { floors as floorData, knownRoute, localizationResult, unknownRoute } from "./data/mockData";
import { FloorsScreen } from "./screens/FloorsScreen";
import { CreateFloorFlow } from "./screens/CreateFloorFlow";
import { LocateScreen } from "./screens/LocateScreen";
import { NavigateScreen } from "./screens/NavigateScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import type { FloorMapData, LocalizationResult, RoutePlan, TabKey } from "./types";

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>("floors");
  const [floors, setFloors] = useState<FloorMapData[]>(floorData);
  const [selectedFloorId, setSelectedFloorId] = useState(floorData[0].id);
  const [localization, setLocalization] = useState<LocalizationResult | null>(null);
  const [route, setRoute] = useState<RoutePlan | null>(null);
  const [showGuide, setShowGuide] = useState(false);
  const [showCreateFloor, setShowCreateFloor] = useState(false);
  const [showFloorDetail, setShowFloorDetail] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);

  const selectedFloor = useMemo<FloorMapData>(
    () => floors.find((floor) => floor.id === selectedFloorId) ?? floors[0],
    [floors, selectedFloorId]
  );

  useEffect(() => {
    if (window.localStorage.getItem("ogen_has_seen_guide") !== "true") {
      setShowGuide(true);
    }
    setIsAdmin(window.localStorage.getItem("ogen_is_admin") === "true");
  }, []);

  function handleAdminChange(nextValue: boolean) {
    setIsAdmin(nextValue);
    window.localStorage.setItem("ogen_is_admin", String(nextValue));
    if (!nextValue) {
      setShowCreateFloor(false);
    }
  }

  function closeGuide() {
    window.localStorage.setItem("ogen_has_seen_guide", "true");
    setShowGuide(false);
  }

  function handleAnalyzeImage() {
    setLocalization(localizationResult);
  }

  function handleKnownNavigation() {
    setRoute(knownRoute);
  }

  function handleUnknownNavigation() {
    setLocalization(localizationResult);
    setRoute(unknownRoute);
  }

  return (
    <AppShell activeTab={activeTab} onTabChange={setActiveTab}>
      {activeTab === "floors" ? (
        showCreateFloor ? (
          <CreateFloorFlow onBack={() => setShowCreateFloor(false)} onComplete={() => setShowCreateFloor(false)} />
        ) : (
          <FloorsScreen
            floors={floors}
            selectedFloor={selectedFloor}
            showDetail={showFloorDetail}
            isAdmin={isAdmin}
            onSelectFloor={(floorId) => {
              setSelectedFloorId(floorId);
              setShowFloorDetail(true);
            }}
            onUpdateFloor={(updatedFloor) => {
              setFloors((currentFloors) =>
                currentFloors.map((floor) => (floor.id === updatedFloor.id ? updatedFloor : floor))
              );
            }}
            onBackToFloors={() => setShowFloorDetail(false)}
            onOpenLocate={() => setActiveTab("locate")}
            onOpenNavigate={() => setActiveTab("navigate")}
            onCreateFloor={() => {
              if (isAdmin) setShowCreateFloor(true);
            }}
          />
        )
      ) : null}

      {activeTab === "locate" ? (
        <LocateScreen
          floor={selectedFloor}
          result={localization}
          onAnalyze={handleAnalyzeImage}
          onNavigate={() => {
            setRoute(unknownRoute);
            setActiveTab("navigate");
          }}
        />
      ) : null}

      {activeTab === "navigate" ? (
        <NavigateScreen
          floor={selectedFloor}
          localization={localization}
          route={route}
          onKnownRoute={handleKnownNavigation}
          onUnknownRoute={handleUnknownNavigation}
        />
      ) : null}

      {activeTab === "settings" ? <SettingsScreen isAdmin={isAdmin} onAdminChange={handleAdminChange} /> : null}
      <QuickStartGuide open={showGuide} onClose={closeGuide} />
    </AppShell>
  );
}
