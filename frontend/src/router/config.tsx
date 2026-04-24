import { RouteObject, Navigate } from "react-router-dom";
import LoginPage from "../pages/auth/login";
import RegisterPage from "../pages/auth/register";
import ForgotPasswordPage from "../pages/auth/forgot-password";
import WorkbenchLayout from "../pages/workbench/layout";
import AiChatPage from "../pages/workbench/ai-chat/page";
import FilesPage from "../pages/workbench/files/page";
import FileDetailPage from "../pages/workbench/files/detail";
import UsersPage from "../pages/workbench/admin/users/page";
import SettingsPage from "../pages/workbench/admin/settings/page";
import NotFound from "../pages/NotFound";

const routes: RouteObject[] = [
  { path: "/", element: <Navigate to="/login" replace /> },
  { path: "/login", element: <LoginPage /> },
  { path: "/register", element: <RegisterPage /> },
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  {
    path: "/workbench",
    element: <WorkbenchLayout />,
    children: [
      { index: true, element: <AiChatPage /> },
      { path: "ai-chat", element: <AiChatPage /> },
      { path: "files", element: <FilesPage /> },
      { path: "files/:id", element: <FileDetailPage /> },
      { path: "admin/users", element: <UsersPage /> },
      { path: "admin/settings", element: <SettingsPage /> },
    ],
  },
  { path: "*", element: <NotFound /> },
];

export default routes;
