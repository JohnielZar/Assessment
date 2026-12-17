import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { AuthProvider } from "@/lib/auth";
import { mockApi } from "@/test/utils";
import LoginPage from "./LoginPage";

const teacher = { id: 3, username: "teacher.reyes", email: null, full_name: "Ana Reyes", role: "teacher", role_name: "Teacher", school: null,
  is_active: true, must_change_password: false, last_login_at: null, created_at: "2026-01-01T00:00:00Z", permissions: [] };

function renderLogin() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/login"]}>
        <ToastProvider>
          <AuthProvider>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/dashboard" element={<p>Teacher dashboard</p>} />
              <Route path="/change-password" element={<p>Change password</p>} />
            </Routes>
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("LoginPage", () => {
  it("validates required fields before calling the server", async () => {
    const { calls } = mockApi({ "GET /auth/me": () => ({ status: 401, body: { detail: "Not authenticated" } }) });
    renderLogin();
    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(screen.getByText("Enter your username, email or LRN.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/auth/login")).toBe(false);
  });

  it("shows the server's message for wrong credentials", async () => {
    mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "Not authenticated" } }),
      "POST /auth/login": () => ({ status: 401, body: { detail: "Invalid username or password." } }),
    });
    renderLogin();
    await userEvent.type(await screen.findByLabelText("Username, email or LRN"), "teacher.reyes");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-pass1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Invalid username or password.")).toBeInTheDocument();
  });

  it("signs in and opens the role's home page", async () => {
    const { calls } = mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "Not authenticated" } }),
      "POST /auth/login": () => ({ body: { user: teacher } }),
    });
    renderLogin();
    await userEvent.type(await screen.findByLabelText("Username, email or LRN"), "  teacher.reyes ");
    await userEvent.type(screen.getByLabelText("Password"), "TeacherDemo2026");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Teacher dashboard")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/auth/login")!.body).toEqual({ identifier: "teacher.reyes", password: "TeacherDemo2026" });
  });

  it("shows the school's data-privacy notice before sign-in", async () => {
    mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "Not authenticated" } }),
      "GET /settings/notice": () => ({ body: { platform_name: "ASSESSIFY", data_privacy_notice: "Processed under RA 10173." } }),
    });
    renderLogin();
    expect(await screen.findByTestId("privacy-notice")).toHaveTextContent("Processed under RA 10173.");
  });

  it("forces a password change for accounts with a temporary password", async () => {
    mockApi({
      "GET /auth/me": () => ({ status: 401, body: { detail: "Not authenticated" } }),
      "POST /auth/login": () => ({ body: { user: { ...teacher, must_change_password: true } } }),
    });
    renderLogin();
    await userEvent.type(await screen.findByLabelText("Username, email or LRN"), "teacher.reyes");
    await userEvent.type(screen.getByLabelText("Password"), "Temp12345");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Change password")).toBeInTheDocument();
  });
});
