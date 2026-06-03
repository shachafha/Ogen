import { Outlet } from "react-router";
import { Toaster } from "sonner";

export function Layout() {
  return (
    <div className="min-h-screen bg-background">
      <Outlet />
      <Toaster position="top-center" richColors />
    </div>
  );
}
