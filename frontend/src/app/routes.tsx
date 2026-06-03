import { createBrowserRouter } from "react-router";
import { MapScreen } from "./screens/MapScreen";
import { Settings } from "./screens/Settings";
import { CreateFloor } from "./screens/CreateFloor";
import { NotFound } from "./screens/NotFound";
import { Layout } from "./Layout";

export const router = createBrowserRouter([
  {
    path: "/",
    Component: Layout,
    children: [
      { index: true, Component: MapScreen },
      { path: "settings", Component: Settings },
      { path: "create-floor", Component: CreateFloor },
      { path: "edit-floor/:floorId", Component: CreateFloor },
      { path: "*", Component: NotFound },
    ],
  },
]);
