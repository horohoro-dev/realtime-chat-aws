import type { RouteObject } from "react-router";
import { RootLayout } from "./layouts/RootLayout.tsx";
import { ChatPage } from "./pages/ChatPage.tsx";
import { HomePage } from "./pages/HomePage.tsx";
import { ProfilePage } from "./pages/ProfilePage.tsx";
import { RoomCreatePage } from "./pages/RoomCreatePage.tsx";

export const routes: RouteObject[] = [
  {
    path: "/",
    Component: RootLayout,
    children: [
      { index: true, Component: HomePage },
      { path: "rooms/new", Component: RoomCreatePage },
      { path: "rooms/:roomId", Component: ChatPage },
      { path: "profile", Component: ProfilePage },
    ],
  },
];
