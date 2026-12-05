import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppSidebar } from "./app-sidebar";

vi.mock("~/components/auth/session-store", () => ({
  useCurrentUser: () => ({
    id: "EMP-0001",
    firstName: "Ana",
    lastName: "Admin",
    cuil: "27123456780",
    phone: "11111111",
    email: "ana@empresa.com",
    hireDate: "01/01/2025",
    hireDateISO: "2025-01-01",
    position: "Administradora",
    role: "administrador",
  }),
  logoutUser: vi.fn(),
}));

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppSidebar collapsed={false} />
    </MemoryRouter>
  );
}

describe("AppSidebar", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("mantiene las secciones plegadas por defecto y las despliega al hacer clic", () => {
    renderAt("/dashboard");

    expect(
      screen.getByRole("link", { name: "Compras y abastecimiento" })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Facturas de proveedor" })
    ).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Expandir Compras y abastecimiento" })
    );

    expect(
      screen.getByRole("link", { name: "Facturas de proveedor" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Contraer Compras y abastecimiento" })
    ).toHaveAttribute("aria-expanded", "true");
  });

  it("abre automáticamente la sección de la ruta actual", async () => {
    renderAt("/purchases/invoices");

    await waitFor(() => {
      expect(
        screen.getByRole("link", { name: "Facturas de proveedor" })
      ).toBeInTheDocument();
    });
    expect(
      screen.getByRole("button", { name: "Contraer Compras y abastecimiento" })
    ).toHaveAttribute("aria-expanded", "true");
  });

  it("recuerda las secciones abiertas en localStorage", () => {
    window.localStorage.setItem(
      "gc-sidebar-groups",
      JSON.stringify({ compras: true })
    );

    renderAt("/dashboard");

    expect(
      screen.getByRole("link", { name: "Proveedores" })
    ).toBeInTheDocument();
  });
});
