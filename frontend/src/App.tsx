import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { ChatPage } from "@/routes/ChatPage";
import { NewChat } from "@/routes/NewChat";
import { ReportPage } from "@/routes/ReportPage";

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <NewChat /> },
      { path: "/c/:id", element: <ChatPage /> },
      { path: "/c/:id/report", element: <ReportPage /> },
    ],
  },
];

const router = createBrowserRouter(routes);

export default function App() {
  return <RouterProvider router={router} />;
}
