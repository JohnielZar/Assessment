import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { isAnswered, ResponseInput, type ExamQuestion } from "./ResponseInput";

const q = (over: Partial<ExamQuestion>): ExamQuestion => ({ id: 1, question_type: "multiple_choice", stem: "?", points: 1, image_url: null, response_kind: "option", ...over });

describe("ResponseInput", () => {
  it("records the chosen option id for multiple choice", async () => {
    const onChange = vi.fn();
    render(<ResponseInput q={q({ options: [{ id: 11, text: "Seven" }, { id: 12, text: "Eight" }] })} value={null} onChange={onChange} />);
    await userEvent.click(screen.getByLabelText(/Eight/));
    expect(onChange).toHaveBeenCalledWith({ option_id: 12 });
  });

  it("records true/false as a boolean", async () => {
    const onChange = vi.fn();
    render(<ResponseInput q={q({ response_kind: "true_false" })} value={{ value: true }} onChange={onChange} />);
    expect(screen.getByRole("radio", { name: "True" })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByRole("radio", { name: "False" }));
    expect(onChange).toHaveBeenCalledWith({ value: false });
  });

  it("keeps one value per blank", () => {
    const onChange = vi.fn();
    render(<ResponseInput q={q({ response_kind: "blanks", blank_count: 2 })} value={["", ""]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Blank 2"), { target: { value: "Pasig" } });
    expect(onChange).toHaveBeenCalledWith(["", "Pasig"]);
  });

  it("maps matching answers by left-item index", async () => {
    const onChange = vi.fn();
    render(<ResponseInput q={q({ response_kind: "matching", left_items: ["2 + 2", "3 × 3"], right_choices: ["4", "9", "6"] })} value={{}} onChange={onChange} />);
    await userEvent.selectOptions(screen.getByLabelText("Match for 3 × 3"), "9");
    expect(onChange).toHaveBeenCalledWith({ "1": "9" });
  });

  it("disables input when the attempt is locked", () => {
    render(<ResponseInput q={q({ response_kind: "short_text" })} value="x" onChange={() => {}} disabled />);
    expect(screen.getByLabelText("Your answer")).toBeDisabled();
  });
});

describe("isAnswered", () => {
  it("treats blank and whitespace answers as unanswered", () => {
    expect(isAnswered(q({}), { option_id: 3 })).toBe(true);
    expect(isAnswered(q({}), {})).toBe(false);
    expect(isAnswered(q({ response_kind: "true_false" }), { value: false })).toBe(true);
    expect(isAnswered(q({ response_kind: "list" }), ["", "  "])).toBe(false);
    expect(isAnswered(q({ response_kind: "matching" }), { "0": "" })).toBe(false);
    expect(isAnswered(q({ response_kind: "long_text" }), "  ")).toBe(false);
    expect(isAnswered(q({ response_kind: "long_text" }), "An answer")).toBe(true);
  });
});
