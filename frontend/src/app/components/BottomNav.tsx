import { Home, Locate, Navigation, Settings } from "lucide-react";
import { Link, useLocation } from "react-router";

export function BottomNav() {
  const location = useLocation();
  
  const isActive = (path: string) => {
    return location.pathname === path;
  };

  const navItems = [
    { path: "/", icon: Home, label: "Home" },
    { path: "/localize", icon: Locate, label: "Locate" },
    { path: "/navigate", icon: Navigation, label: "Navigate" },
    { path: "/settings", icon: Settings, label: "Settings" },
  ];

  return (
    <nav 
      className="fixed bottom-0 left-0 right-0 bg-white border-t border-border z-50 safe-area-inset-bottom"
      aria-label="Main navigation"
    >
      <div className="max-w-screen-sm mx-auto flex items-center justify-around h-16 px-2">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = isActive(item.path);
          
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`flex flex-col items-center justify-center flex-1 h-full min-w-0 transition-colors ${
                active ? "text-primary" : "text-muted-foreground"
              }`}
              aria-label={item.label}
              aria-current={active ? "page" : undefined}
            >
              <Icon className={`w-6 h-6 ${active ? "stroke-[2.5]" : "stroke-2"}`} />
              <span className="text-xs mt-1 truncate">{item.label}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}