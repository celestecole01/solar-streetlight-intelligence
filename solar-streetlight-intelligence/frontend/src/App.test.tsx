import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App";

class FakeEventSource {
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  addEventListener() {}
  close() {}
}

function mount() {
  globalThis.fetch = vi.fn().mockRejectedValue(new Error("network down")) as unknown as typeof fetch;
  (globalThis as unknown as { EventSource: unknown }).EventSource = FakeEventSource;
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
}

test("renders the eight workspaces in the navigation", () => {
  mount();
  const nav = screen.getByRole("navigation", { name: "Workspaces" });
  expect(nav.querySelectorAll("a").length).toBe(8);
});

test("shows the simulated-data warning for the default Virtual Twin source", () => {
  mount();
  expect(screen.getByRole("note")).toHaveTextContent("SIMULATED");
});

test("shows an error with retry when the backend is unreachable", async () => {
  mount();
  const alerts = await screen.findAllByRole("alert");
  expect(alerts[0]).toHaveTextContent(/network down/i);
});
