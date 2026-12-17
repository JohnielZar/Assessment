import { render, screen } from "@testing-library/react";
import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("renders headings, lists, emphasis and tables", () => {
    const { container } = render(<Markdown text={"## Plan\n- **Bold** step\n- `code` step\n\n1. First\n2. Second\n\n| A | B |\n|---|---|\n| 1 | 2 |"} />);
    expect(screen.getByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(container.querySelector("strong")?.textContent).toBe("Bold");
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "A" })).toBeInTheDocument();
  });

  it("never injects HTML from model output", () => {
    const { container } = render(<Markdown text={'<img src=x onerror="alert(1)"> <script>alert(1)</script> **ok**'} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<script>alert(1)</script>");
  });
});
