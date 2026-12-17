import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockApi, renderRoute } from "@/test/utils";
import ExamPage from "./ExamPage";

const questions = [
  { id: 101, question_type: "multiple_choice", stem: "What is 2 + 5?", points: 1, image_url: null, response_kind: "option",
    options: [{ id: 1, text: "6", label: "A" }, { id: 2, text: "7", label: "B" }] },
  { id: 102, question_type: "true_false", stem: "Zero is an integer.", points: 1, image_url: null, response_kind: "true_false" },
];

function attempt(over: Record<string, unknown> = {}) {
  const now = new Date();
  return {
    attempt_id: 5, assessment_id: 9, title: "Integers Quiz", instructions: "Answer all items.", status: "in_progress",
    attempt_number: 1, max_attempts: 1, deadline_at: new Date(now.getTime() + 20 * 60_000).toISOString(), remaining_seconds: 1200,
    server_time: now.toISOString(), total_points: 2, questions, answers: {}, ...over,
  };
}

const result = { status: "graded", already_submitted: false, result_visible: true, message: "Your examination was submitted.",
  result: { score: 2, max_score: 2, percentage: 100, passed: true } };

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("ExamPage", () => {
  it("autosaves answers and flags to the server", async () => {
    const { calls } = mockApi({
      "GET /student/attempts/5": () => ({ body: attempt() }),
      "PUT /student/attempts/5/answers": () => ({ body: { saved_at: new Date().toISOString(), remaining_seconds: 1190 } }),
    });
    renderRoute(<ExamPage />, { path: "/student/exam/:attemptId", route: "/student/exam/5" });
    await userEvent.click(await screen.findByRole("button", { name: "Begin examination" }));
    await userEvent.click(screen.getByLabelText(/7/));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true), { timeout: 4000 });
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.body.answers).toEqual([{ question_id: 101, response: { option_id: 2 }, flagged: false }]);
    expect(await screen.findByText(/Saved/)).toBeInTheDocument();
    expect(localStorage.getItem("assessify-exam-5")).toBeNull(); // nothing left unsent
  });

  it("restores unsent answers kept on the device after a refresh", async () => {
    localStorage.setItem("assessify-exam-5", JSON.stringify({ 102: { response: { value: true }, flagged: true } }));
    const { calls } = mockApi({
      "GET /student/attempts/5": () => ({ body: attempt() }),
      "PUT /student/attempts/5/answers": () => ({ body: { saved_at: new Date().toISOString(), remaining_seconds: 1190 } }),
    });
    renderRoute(<ExamPage />, { path: "/student/exam/:attemptId", route: "/student/exam/5" });
    // resumes straight into the exam and re-sends the restored answer
    await screen.findByText("What is 2 + 5?");
    await waitFor(() => expect(calls.filter((c) => c.method === "PUT").length).toBeGreaterThan(0), { timeout: 20000 });
    const sent = calls.filter((c) => c.method === "PUT").flatMap((c) => c.body.answers);
    expect(sent).toContainEqual({ question_id: 102, response: { value: true }, flagged: true });
  }, 25000);

  it("submits exactly once even when the confirm button is pressed twice", async () => {
    const { calls } = mockApi({
      "GET /student/attempts/5": () => ({ body: attempt() }),
      "PUT /student/attempts/5/answers": () => ({ body: { saved_at: new Date().toISOString(), remaining_seconds: 1190 } }),
      "POST /student/attempts/5/submit": () => ({ body: result }),
    });
    renderRoute(<ExamPage />, { path: "/student/exam/:attemptId", route: "/student/exam/5" });
    await userEvent.click(await screen.findByRole("button", { name: "Begin examination" }));
    await userEvent.click(screen.getAllByRole("button", { name: /Submit/ })[0]);
    expect(await screen.findByText("Submit examination?")).toBeInTheDocument();
    expect(screen.getByText(/2 question\(s\) have no answer/)).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: "Submit now" });
    await act(async () => { confirm.click(); confirm.click(); });
    expect(await screen.findByText("Examination submitted")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST" && c.path.endsWith("/submit"))).toHaveLength(1);
  });

  it("shows the submitted state instead of the questions for a finished attempt", async () => {
    mockApi({ "GET /student/attempts/5": () => ({ body: attempt({ status: "graded", auto_submitted: true, questions: undefined }) }) });
    renderRoute(<ExamPage />, { path: "/student/exam/:attemptId", route: "/student/exam/5" });
    expect(await screen.findByText("Examination submitted")).toBeInTheDocument();
    expect(screen.getByText(/Time ran out/)).toBeInTheDocument();
    expect(screen.queryByText("What is 2 + 5?")).toBeNull();
  });

  it("keeps answers on the device when the connection drops", async () => {
    mockApi({
      "GET /student/attempts/5": () => ({ body: attempt() }),
      "PUT /student/attempts/5/answers": () => ({ status: 503, body: { detail: "Service unavailable" } }),
    });
    renderRoute(<ExamPage />, { path: "/student/exam/:attemptId", route: "/student/exam/5" });
    await userEvent.click(await screen.findByRole("button", { name: "Begin examination" }));
    await userEvent.click(screen.getByLabelText(/7/));
    expect((await screen.findAllByText(/answers kept on this device/i, {}, { timeout: 4000 })).length).toBeGreaterThan(0);
    expect(JSON.parse(localStorage.getItem("assessify-exam-5")!)).toEqual({ 101: { response: { option_id: 2 }, flagged: false } });
  });
});
