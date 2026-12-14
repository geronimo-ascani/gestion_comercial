import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { LineItemsEditor } from "./line-items-editor";

describe("LineItemsEditor", () => {
  it("avisa que los precios provienen del precio de compra en órdenes de compra", () => {
    render(
      <LineItemsEditor
        products={[]}
        priceMode="purchase"
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByRole("note")).toHaveTextContent(
      "precio de compra de cada producto, correspondiente a la última compra realizada",
    );
  });

  it("no muestra el aviso en pedidos ni presupuestos de venta", () => {
    render(
      <LineItemsEditor products={[]} priceMode="sale" onChange={vi.fn()} />,
    );

    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});
