import type { TabKey } from "../types";
import { Home, LocateFixed, Navigation, Settings } from "lucide-react";

const tabs: Array<{ key: TabKey; label: string; icon: typeof Home }> = [
  { key: "floors", label: "Places", icon: Home },
  { key: "locate", label: "Locate", icon: LocateFixed },
  { key: "navigate", label: "Navigate", icon: Navigation },
  { key: "settings", label: "Settings", icon: Settings }
];

interface BottomNavigationProps {
  activeTab: TabKey;
  onTabChange: (tab: TabKey) => void;
}

export function BottomNavigation({ activeTab, onTabChange }: BottomNavigationProps) {
  return (
    <nav className="bottom-nav" aria-label="Primary navigation">
      {tabs.map((tab) => {
        const Icon = tab.icon;
        return (
          <button
            key={tab.key}
            type="button"
            className={`bottom-nav__item ${activeTab === tab.key ? "is-active" : ""}`}
            onClick={() => onTabChange(tab.key)}
            aria-current={activeTab === tab.key ? "page" : undefined}
          >
            <Icon className="bottom-nav__icon" strokeWidth={activeTab === tab.key ? 2.5 : 2} />
            <span>{tab.label}</span>
          </button>
        );
      })}
    </nav>
  );
}
