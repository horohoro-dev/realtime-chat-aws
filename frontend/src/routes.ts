import { type RouteObject, replace } from "react-router";
import { RootLayout } from "./layouts/RootLayout.tsx";
import { ChatPage } from "./pages/ChatPage.tsx";
import { HomePage } from "./pages/HomePage.tsx";

export const routes: RouteObject[] = [
  {
    path: "/",
    Component: RootLayout,
    children: [
      { index: true, Component: HomePage },
      { path: "rooms/new", loader: () => replace("/") },
      { path: "rooms/:roomId", Component: ChatPage },
      { path: "profile", loader: () => replace("/") },
    ],
  },
];
