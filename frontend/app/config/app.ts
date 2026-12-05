import {
  LayoutDashboard,
  Package,
  ShoppingCart,
  ShoppingBag,
  Truck,
  Users,
  UsersRound,
  Receipt,
  FileText,
  BarChart3,
  Building2,
  type LucideIcon,
} from "lucide-react";

import type { EmployeeRole } from "~/components/employees/employees-types";
import { ALL_ROLES } from "~/lib/permissions";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  roles: readonly EmployeeRole[];
}

export interface NavGroup {
  id: string;
  label: string;
  icon: LucideIcon;
  /** Enlace de la página principal de la sección. */
  header: NavItem;
  /** Subpáginas que se muestran al desplegar la sección. */
  items: NavItem[];
}

export type NavEntry =
  | { kind: "item"; item: NavItem }
  | { kind: "group"; group: NavGroup };

export const appConfig = {
  title: "Gestión Comercial",
};

const dashboard: NavItem = {
  to: "/dashboard",
  label: "Panel",
  icon: LayoutDashboard,
  roles: ["administrador"],
};

const products: NavItem = {
  to: "/products",
  label: "Productos",
  icon: Package,
  roles: ALL_ROLES,
};

const sales: NavGroup = {
  id: "ventas",
  label: "Ventas",
  icon: ShoppingCart,
  header: {
    to: "/sales",
    label: "Ventas",
    icon: ShoppingCart,
    roles: ["administrador", "ventas"],
  },
  items: [
    {
      to: "/customers",
      label: "Clientes",
      icon: Users,
      roles: ["administrador", "ventas"],
    },
    {
      to: "/payments",
      label: "Pagos",
      icon: Receipt,
      roles: ["administrador", "ventas"],
    },
  ],
};

const purchases: NavGroup = {
  id: "compras",
  label: "Compras y abastecimiento",
  icon: ShoppingBag,
  header: {
    to: "/purchases",
    label: "Compras",
    icon: ShoppingBag,
    roles: ["administrador", "abastecimiento"],
  },
  items: [
    {
      to: "/purchases/invoices",
      label: "Facturas de proveedor",
      icon: FileText,
      roles: ["administrador", "abastecimiento"],
    },
    {
      to: "/providers",
      label: "Proveedores",
      icon: Truck,
      roles: ["administrador", "abastecimiento"],
    },
  ],
};

const employees: NavItem = {
  to: "/employees",
  label: "Empleados",
  icon: UsersRound,
  roles: ["administrador"],
};

const analytics: NavItem = {
  to: "/analytics",
  label: "Analíticas",
  icon: BarChart3,
  roles: ALL_ROLES,
};

const company: NavItem = {
  to: "/company",
  label: "Mi empresa",
  icon: Building2,
  roles: ALL_ROLES,
};

/** Orden del menú lateral; las secciones se pueden plegar. */
export const navEntries: NavEntry[] = [
  { kind: "item", item: dashboard },
  { kind: "item", item: products },
  { kind: "group", group: sales },
  { kind: "group", group: purchases },
  { kind: "item", item: employees },
  { kind: "item", item: analytics },
  { kind: "item", item: company },
];

/** Lista plana que usan los permisos y el menú compacto. */
export const navItems: NavItem[] = navEntries.flatMap((entry) =>
  entry.kind === "item"
    ? [entry.item]
    : [entry.group.header, ...entry.group.items]
);
