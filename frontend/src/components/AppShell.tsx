import type { ReactNode } from "react";
import type { TabKey } from "../types";
import { BottomNavigation } from "./BottomNavigation";

interface AppShellProps {
  activeTab: TabKey;
  onTabChange: (tab: TabKey) => void;
  children: ReactNode;
}

export function AppShell({ activeTab, onTabChange, children }: AppShellProps) {
  return (
    <div className={`app-shell app-shell--${activeTab}`}>
      <main className="app-content" tabIndex={-1}>
        {children}
      </main>
      <BottomNavigation activeTab={activeTab} onTabChange={onTabChange} />
    </div>
  );
}
