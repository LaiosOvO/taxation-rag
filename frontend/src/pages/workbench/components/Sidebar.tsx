import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import type { UserInfo } from "../../../services/auth";

interface MenuItem {
  id: string;
  name: string;
  icon: string;
  path: string;
}

interface MenuTreeGroup {
  id: string;
  name: string;
  icon: string;
  children: MenuItem[];
}

interface SidebarProps {
  collapsed: boolean;
  mobileOpen: boolean;
  onClose: () => void;
  onToggle: () => void;
  user?: UserInfo | null;
}

const STATIC_MENU: MenuTreeGroup[] = [
  {
    id: "g-work",
    name: "业务功能",
    icon: "ri-briefcase-line",
    children: [
      { id: "m-chat", name: "税务解答助手", icon: "ri-chat-ai-line", path: "/workbench/ai-chat" },
      { id: "m-files", name: "文件管理", icon: "ri-folders-line", path: "/workbench/files" },
    ],
  },
  {
    id: "g-admin",
    name: "系统管理",
    icon: "ri-settings-3-line",
    children: [
      { id: "m-users", name: "用户管理", icon: "ri-user-3-line", path: "/workbench/admin/users" },
      { id: "m-settings", name: "系统设置", icon: "ri-settings-4-line", path: "/workbench/admin/settings" },
    ],
  },
];

export default function Sidebar({ collapsed, mobileOpen, onClose, onToggle, user: _user }: SidebarProps) {
  const location = useLocation();
  const menuTree = STATIC_MENU;
  const [expandedGroups, setExpandedGroups] = useState<string[]>(() => STATIC_MENU.map((g) => g.id));
  const loading = false;

  const toggleGroup = (id: string) => {
    setExpandedGroups((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const isActive = (path: string) => {
    // Exact match for the path itself
    if (location.pathname === path) return true;
    // For child routes, only match if no sibling menu item has a more specific path
    // This prevents /workbench/content-sub from matching when on /workbench/content-sub/reports
    const allPaths = menuTree.flatMap((g) => g.children.map((c) => c.path));
    const isChildRoute = location.pathname.startsWith(path + "/");
    if (isChildRoute) {
      // Check if there's a more specific menu path that matches
      const hasMoreSpecificMatch = allPaths.some(
        (p) => p !== path && p.startsWith(path + "/") && (location.pathname === p || location.pathname.startsWith(p + "/"))
      );
      return !hasMoreSpecificMatch;
    }
    return false;
  };

  return (
    <>
      {/* Mobile Overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 bg-black/40 z-30 lg:hidden" onClick={onClose} />
      )}

      {/* Sidebar */}
      <aside
        className={`
          fixed top-0 left-0 h-full bg-[#1A2B3C] z-40 flex flex-col transition-all duration-300
          ${collapsed ? "w-16" : "w-56"}
          ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}
        `}
      >
        {/* Logo */}
        <div className="h-14 flex items-center px-4 border-b border-white/10 flex-shrink-0">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <img
              src="https://public.readdy.ai/ai/img_res/a84828b1-10f3-4f8c-851b-b2f4fe56a73c.png"
              alt="税务解答RAG"
              className="w-8 h-8 object-contain flex-shrink-0 brightness-0 invert"
            />
            {!collapsed && (
              <span className="text-white text-sm font-semibold whitespace-nowrap">税务解答RAG</span>
            )}
          </div>
          {mobileOpen && (
            <button onClick={onClose} className="ml-auto text-white/50 hover:text-white lg:hidden cursor-pointer">
              <i className="ri-close-line text-lg" />
            </button>
          )}
        </div>

        {/* Menu */}
        <nav className="flex-1 overflow-y-auto py-3 px-2 space-y-1">
          {loading ? (
            <div className="px-2.5 py-4">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-8 bg-white/5 rounded-lg mb-2 animate-pulse" />
              ))}
            </div>
          ) : (
            menuTree.map((group) => (
              <div key={group.id}>
                {/* Group Header */}
                <button
                  onClick={() => toggleGroup(group.id)}
                  className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left group transition-colors ${
                    expandedGroups.includes(group.id) ? "text-white" : "text-white/50 hover:text-white"
                  } cursor-pointer`}
                >
                  <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
                    <i className={`${group.icon} text-base`} />
                  </div>
                  {!collapsed && (
                    <>
                      <span className="flex-1 text-xs font-semibold tracking-wide truncate">{group.name}</span>
                      <i className={`ri-arrow-${expandedGroups.includes(group.id) ? "up" : "down"}-s-line text-xs opacity-60`} />
                    </>
                  )}
                </button>

                {/* Children */}
                {expandedGroups.includes(group.id) && group.children.length > 0 && (
                  <div className="mt-0.5 space-y-0.5">
                    {group.children.map((item) => (
                      <Link
                        key={item.id}
                        to={item.path}
                        onClick={onClose}
                        title={collapsed ? item.name : undefined}
                        className={`flex items-center gap-2.5 px-2.5 py-2 rounded-lg transition-colors ${
                          isActive(item.path)
                            ? "bg-[#0EA5A0] text-white"
                            : "text-white/60 hover:bg-white/10 hover:text-white"
                        } ${collapsed ? "justify-center" : ""}`}
                      >
                        <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
                          <i className={`${item.icon || "ri-file-line"} text-sm`} />
                        </div>
                        {!collapsed && (
                          <span className="text-sm truncate">{item.name}</span>
                        )}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </nav>

        {/* Collapse Toggle Button */}
        <div className="px-2 py-2 border-t border-white/10">
          <button
            onClick={onToggle}
            title={collapsed ? "展开侧边栏" : "收起侧边栏"}
            className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-white/50 hover:text-white hover:bg-white/10 transition-colors cursor-pointer ${collapsed ? "justify-center" : ""}`}
          >
            <div className="w-5 h-5 flex items-center justify-center flex-shrink-0">
              <i className={`${collapsed ? "ri-menu-unfold-line" : "ri-menu-fold-line"} text-base`} />
            </div>
            {!collapsed && (
              <span className="text-xs font-medium">收起菜单</span>
            )}
          </button>
        </div>

      </aside>
    </>
  );
}
