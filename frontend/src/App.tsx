import { createBrowserRouter, RouterProvider, useParams, type RouteObject } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { ChatPage } from "@/routes/ChatPage";
import { NewChat } from "@/routes/NewChat";
import { ReportPage } from "@/routes/ReportPage";

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <NewChat /> },
      { path: "/c/:id", element: <ChatRoute /> },
      { path: "/c/:id/report", element: <ReportPage /> },
    ],
  },
];

// Keyed on the id so switching chats remounts the page: the draft, preview and
// keep-clear choices belong to one conversation.
function ChatRoute() {
  const { id = "" } = useParams();
  return <ChatPage key={id} id={id} />;
}

const router = createBrowserRouter(routes);

export default function App() {
  return <RouterProvider router={router} />;
}
