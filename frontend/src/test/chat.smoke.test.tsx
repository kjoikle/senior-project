import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { client } from "@/api";
import { SCRIPTED_TURN } from "@/api/mock/fixtures";
import { routes } from "@/App";

it("sends a message, streams the reply, and fills the findings panel", async () => {
  const { id } = await client.createConversation();
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/c/${id}`] })} />);

  await userEvent.type(await screen.findByLabelText("Message"), "My daughter has asthma{Enter}");

  expect(await screen.findByText("My daughter has asthma")).toBeInTheDocument();
  expect(await screen.findByText(/Here's a firmer version/)).toBeInTheDocument();

  const latest = screen.getAllByRole("region", { name: "Latest message findings" })[0];
  for (const finding of SCRIPTED_TURN.findings) {
    expect(await within(latest).findByText(finding.description)).toBeInTheDocument();
  }

  // "What the provider saw" swaps in the masked text with highlighted placeholders.
  await userEvent.click(screen.getAllByLabelText("What the provider saw")[0]);
  expect((await screen.findAllByText("[PERSON_3]"))[0].tagName).toBe("MARK");
});

it("previews masking while typing and sends a spelling the user unmasked as is", async () => {
  const { id } = await client.createConversation();
  const send = vi.spyOn(client, "sendMessage");
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/c/${id}`] })} />);

  await userEvent.type(await screen.findByLabelText("Message"), "Who runs Apple?");
  const chip = await screen.findByRole("button", { name: /Apple/ });
  expect(chip).toHaveAttribute("aria-pressed", "false");

  await userEvent.click(chip);
  expect(chip).toHaveAttribute("aria-pressed", "true");
  expect(chip).toHaveTextContent("sent as is");

  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(send).toHaveBeenCalledWith(
    expect.objectContaining({ text: "Who runs Apple?", keep_clear: ["apple"] }),
    expect.any(AbortSignal),
  );
  send.mockRestore();
});
