import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { client, NotFoundError } from "@/api";
import { DEMO_CONVERSATION_ID, SCRIPTED_TURN } from "@/api/mock/fixtures";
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

it("shows quotes and safer phrasings on findings", async () => {
  const { id } = await client.createConversation();
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/c/${id}`] })} />);

  await userEvent.type(await screen.findByLabelText("Message"), "My daughter has asthma{Enter}");

  const latest = screen.getAllByRole("region", { name: "Latest message findings" })[0];
  expect(await within(latest).findByText("“has asthma”")).toBeInTheDocument();
  expect(within(latest).getByText("has a health condition")).toBeInTheDocument();
});

it("loads inferences on the report page, and offers a retry when analysis fails", async () => {
  const { id } = await client.createConversation();
  const getInferences = vi
    .spyOn(client, "getInferences")
    .mockRejectedValueOnce(new Error("503"))
    .mockResolvedValueOnce({ inferences: [SCRIPTED_TURN.inference], turn_count: 1 });
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/c/${id}/report`] })} />);

  await userEvent.click(await screen.findByRole("button", { name: "Try again" }));

  expect(await screen.findByText(SCRIPTED_TURN.inference.value)).toBeInTheDocument();
  expect(getInferences).toHaveBeenCalledTimes(2);
  getInferences.mockRestore();
});

function sidebarLink(id: string): HTMLAnchorElement | null {
  return screen.getByRole("navigation", { name: "Conversations" }).querySelector(`a[href="/c/${id}"]`);
}

it("lists a chat in the sidebar once it has a turn, titled with its masked first message", async () => {
  const { id } = await client.createConversation();
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/c/${id}`] })} />);

  await waitFor(() => expect(sidebarLink(DEMO_CONVERSATION_ID)).not.toBeNull());
  expect(sidebarLink(id)).toBeNull();

  // Hold the reply open before `done` to look at the sidebar mid-stream.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  const realSend = client.sendMessage.bind(client);
  const send = vi.spyOn(client, "sendMessage").mockImplementation(async function* (request, signal) {
    for await (const event of realSend(request, signal)) {
      if (event.type === "done") await held;
      yield event;
    }
  });

  await userEvent.type(await screen.findByLabelText("Message"), "My daughter has asthma{Enter}");

  // Switching chats is blocked while the reply streams.
  await waitFor(() => expect(sidebarLink(DEMO_CONVERSATION_ID)).toHaveAttribute("aria-disabled", "true"));
  expect(screen.getByRole("button", { name: /New chat/ })).toBeDisabled();
  release();
  await waitFor(() => expect(sidebarLink(id)).not.toBeNull());
  expect(sidebarLink(DEMO_CONVERSATION_ID)).not.toHaveAttribute("aria-disabled");
  send.mockRestore();
  expect(sidebarLink(id)).toHaveTextContent(SCRIPTED_TURN.userMasked);
  expect(sidebarLink(id)).toHaveAttribute("aria-current", "page");
});

it("deletes the current chat and leaves it", async () => {
  const { id } = await client.createConversation();
  const router = createMemoryRouter(routes, { initialEntries: [`/c/${id}`] });
  render(<RouterProvider router={router} />);
  await userEvent.type(await screen.findByLabelText("Message"), "Hello{Enter}");
  await waitFor(() => expect(sidebarLink(id)).not.toBeNull());
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);

  await userEvent.click(within(sidebarLink(id)!.parentElement!).getByRole("button", { name: "Delete chat" }));

  await waitFor(() => expect(sidebarLink(id)).toBeNull());
  await waitFor(() => expect(router.state.location.pathname).not.toBe(`/c/${id}`));
  await expect(client.getConversation(id)).rejects.toBeInstanceOf(NotFoundError);
  confirm.mockRestore();
});
