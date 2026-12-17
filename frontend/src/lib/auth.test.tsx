import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { AuthProvider, useAuth } from "@/lib/auth";
import { mockApi } from "@/test/utils";

const learner = { id: 9, username: "999100000001", email: null, full_name: "Demo Learner", role: "student", role_name: "Student",
  school: null, is_active: true, must_change_password: false, last_login_at: null, created_at: "2026-01-01T00:00:00Z", permissions: [] };

function Probe() {
  const { user, loading } = useAuth();
  return <p>{loading ? "loading" : user ? `signed in as ${user.full_name}` : "signed out"}</p>;
}

function renderWith(qc: QueryClient) {
  return render(<QueryClientProvider client={qc}><AuthProvider><Probe /></AuthProvider></QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("AuthProvider", () => {
  it("keeps public cached data when the visitor was never signed in", async () => {
    mockApi({ "GET /auth/me": () => ({ status: 401, body: { detail: "Authentication required." } }) });
    const qc = new QueryClient();
    qc.setQueryData(["privacy-notice"], { data_privacy_notice: "RA 10173 notice" });
    renderWith(qc);
    expect(await screen.findByText("signed out")).toBeInTheDocument();
    expect(qc.getQueryData(["privacy-notice"])).toEqual({ data_privacy_notice: "RA 10173 notice" });
  });

  it("clears cached data when a signed-in session expires", async () => {
    let meStatus = 200;
    mockApi({
      "GET /auth/me": () => (meStatus === 200 ? { body: learner } : { status: 401, body: { detail: "Session expired." } }),
      "GET /student/dashboard": () => ({ status: 401, body: { detail: "Session expired." } }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderWith(qc);
    expect(await screen.findByText("signed in as Demo Learner")).toBeInTheDocument();
    qc.setQueryData(["private-results"], { score: 42 });
    meStatus = 401;
    await expect(qc.fetchQuery({ queryKey: ["dash"], queryFn: () => import("@/lib/api").then((m) => m.api.get("/student/dashboard")) }))
      .rejects.toThrow();
    await waitFor(() => expect(screen.getByText("signed out")).toBeInTheDocument());
    expect(qc.getQueryData(["private-results"])).toBeUndefined();
  });
});
