import { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router";
import { ChevronDown, LayoutDashboard, LogOut } from "lucide-react";

import { cn } from "~/lib/utils";
import { Separator } from "~/components/ui/separator";
import { Badge } from "~/components/ui/badge";
import { Button } from "~/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "~/components/ui/dialog";
import {
  appConfig,
  navEntries,
  navItems,
  type NavEntry,
  type NavItem,
} from "~/config/app";
import { employeeRoleLabels } from "~/components/employees/employees-types";
import { logoutUser, useCurrentUser } from "~/components/auth/session-store";
import { navItemsForRole } from "~/lib/permissions";

const GROUPS_KEY = "gc-sidebar-groups";

function readOpenGroups(): Record<string, boolean> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(GROUPS_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    return typeof parsed === "object" && parsed !== null
      ? (parsed as Record<string, boolean>)
      : {};
  } catch {
    return {};
  }
}

function pathInSection(pathname: string, to: string): boolean {
  return pathname === to || pathname.startsWith(`${to}/`);
}

function NavItemLink({
  item,
  collapsed = false,
  nested = false,
}: {
  item: NavItem;
  collapsed?: boolean;
  nested?: boolean;
}) {
  return (
    <NavLink
      to={item.to}
      title={collapsed ? item.label : undefined}
      className={({ isActive }) =>
        cn(
          "flex items-center gap-3 rounded-lg text-sm font-medium transition-colors",
          collapsed ? "justify-center px-0 py-2" : nested ? "px-3 py-1.5" : "px-3 py-2",
          isActive
            ? "bg-sidebar-accent text-sidebar-accent-foreground"
            : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
        )
      }
    >
      <item.icon className="h-4 w-4 shrink-0" />
      {!collapsed && <span className="truncate">{item.label}</span>}
    </NavLink>
  );
}

export function AppSidebar({ collapsed }: { collapsed: boolean }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [openGroups, setOpenGroups] =
    useState<Record<string, boolean>>(readOpenGroups);
  const currentUser = useCurrentUser();
  const role = currentUser?.role;

  const visibleNavItems = navItemsForRole(navItems, role);

  const visibleEntries: NavEntry[] = [];
  if (role) {
    for (const entry of navEntries) {
      if (entry.kind === "item") {
        if (entry.item.roles.includes(role)) visibleEntries.push(entry);
        continue;
      }
      if (!entry.group.header.roles.includes(role)) continue;
      visibleEntries.push({
        kind: "group",
        group: {
          ...entry.group,
          items: entry.group.items.filter((item) => item.roles.includes(role)),
        },
      });
    }
  }

  // La sección de la ruta actual se abre sola al navegar.
  useEffect(() => {
    if (!role) return;
    const activeGroup = navEntries.find(
      (entry) =>
        entry.kind === "group" &&
        entry.group.header.roles.includes(role) &&
        [
          entry.group.header.to,
          ...entry.group.items.map((item) => item.to),
        ].some((to) => pathInSection(location.pathname, to))
    );
    if (!activeGroup || activeGroup.kind !== "group") return;
    const id = activeGroup.group.id;
    setOpenGroups((previous) =>
      previous[id] ? previous : { ...previous, [id]: true }
    );
  }, [location.pathname, role]);

  function toggleGroup(id: string) {
    setOpenGroups((previous) => {
      const next = { ...previous, [id]: !previous[id] };
      try {
        window.localStorage.setItem(GROUPS_KEY, JSON.stringify(next));
      } catch {
        // Sin localStorage el menú sigue funcionando en memoria.
      }
      return next;
    });
  }

  const initials = currentUser
    ? `${currentUser.firstName.charAt(0)}${currentUser.lastName.charAt(0)}`.toUpperCase()
    : "";

  function handleLogout() {
    logoutUser();
    navigate("/login");
  }

  return (
    <aside
      className={cn(
        "fixed inset-y-0 left-0 z-50 flex flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground shadow-sm transition-[width] duration-200",
        collapsed ? "w-16" : "w-[240px]"
      )}
    >
      <div
        className={cn(
          "flex h-16 items-center gap-2",
          collapsed ? "justify-center px-2" : "px-6"
        )}
      >
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white">
          <LayoutDashboard className="h-4 w-4" />
        </div>
        {!collapsed && (
          <span className="text-sm font-semibold">{appConfig.title}</span>
        )}
      </div>

      <Separator />

      <nav
        className={cn(
          "flex-1 space-y-1 overflow-y-auto",
          collapsed ? "p-2" : "p-3"
        )}
      >
        {collapsed
          ? visibleNavItems.map((item) => (
              <NavItemLink key={item.to} item={item} collapsed />
            ))
          : visibleEntries.map((entry) => {
              if (entry.kind === "item") {
                return <NavItemLink key={entry.item.to} item={entry.item} />;
              }

              const { group } = entry;
              const isOpen = openGroups[group.id] ?? false;
              const hasChildren = group.items.length > 0;
              const childActive = group.items.some((item) =>
                pathInSection(location.pathname, item.to)
              );
              const headerActive =
                pathInSection(location.pathname, group.header.to) &&
                !childActive;
              const panelId = `sidebar-group-${group.id}`;

              return (
                <div key={group.id} className="space-y-1">
                  <div
                    className={cn(
                      "flex items-center rounded-lg text-sm font-medium transition-colors",
                      headerActive
                        ? "bg-sidebar-accent text-sidebar-accent-foreground"
                        : childActive
                          ? "text-sidebar-accent-foreground"
                          : "text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
                    )}
                  >
                    <NavLink
                      to={group.header.to}
                      className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-3 py-2"
                    >
                      <group.icon className="h-4 w-4 shrink-0" />
                      <span className="truncate">{group.label}</span>
                    </NavLink>
                    {hasChildren && (
                      <button
                        type="button"
                        onClick={() => toggleGroup(group.id)}
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        aria-label={
                          isOpen
                            ? `Contraer ${group.label}`
                            : `Expandir ${group.label}`
                        }
                        className="mr-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-opacity hover:opacity-70"
                      >
                        <ChevronDown
                          className={cn(
                            "h-4 w-4 transition-transform",
                            !isOpen && "-rotate-90"
                          )}
                        />
                      </button>
                    )}
                  </div>

                  {hasChildren && isOpen && (
                    <div
                      id={panelId}
                      className="ml-5 space-y-1 border-l border-sidebar-border pl-3"
                    >
                      {group.items.map((item) => (
                        <NavItemLink key={item.to} item={item} nested />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
      </nav>

      {currentUser && (
        <>
          <Separator />
          <div
            className={cn(
              "flex items-center gap-3",
              collapsed ? "justify-center p-2" : "p-3"
            )}
          >
            {collapsed ? (
              <button
                type="button"
                aria-label="Cerrar sesión"
                title={`${currentUser.firstName} ${currentUser.lastName} · Cerrar sesión`}
                onClick={() => setLogoutOpen(true)}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-600 text-sm font-semibold text-white transition-opacity hover:opacity-90"
              >
                {initials}
              </button>
            ) : (
              <>
                <div
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-600 text-sm font-semibold text-white"
                  aria-hidden="true"
                >
                  {initials}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm leading-tight font-medium">
                    {currentUser.firstName} {currentUser.lastName}
                  </p>
                  <Badge className="mt-0.5" variant="secondary">
                    {employeeRoleLabels[currentUser.role]}
                  </Badge>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Cerrar sesión"
                  onClick={() => setLogoutOpen(true)}
                >
                  <LogOut className="size-4 text-muted-foreground" />
                </Button>
              </>
            )}
          </div>
        </>
      )}

      <Dialog open={logoutOpen} onOpenChange={setLogoutOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>¿Cerrar sesión?</DialogTitle>
            <DialogDescription>
              Se cerrará la sesión actual y volverá al inicio de sesión.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>
              Cancelar
            </DialogClose>
            <DialogClose
              render={<Button variant="destructive" onClick={handleLogout} />}
            >
              Cerrar sesión
            </DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </aside>
  );
}
