import { emptyDraft, toPayload, validateDraft, withTypeDefaults, type QuestionDraft } from "./draft";

const mc = (over: Partial<QuestionDraft> = {}): QuestionDraft => ({
  ...emptyDraft("multiple_choice"),
  stem: "What is 3 + 4?",
  options: [{ text: "7", is_correct: true }, { text: "6", is_correct: false }, { text: "8", is_correct: false }],
  ...over,
});

describe("validateDraft", () => {
  it("accepts a complete multiple-choice item", () => {
    expect(validateDraft(mc())).toEqual([]);
  });

  it("requires exactly one correct, unique, non-empty option", () => {
    expect(validateDraft(mc({ options: [{ text: "7", is_correct: true }, { text: "7", is_correct: true }] }))).toEqual(
      expect.arrayContaining(["Options must be unique.", "Mark exactly one correct option."]),
    );
    expect(validateDraft(mc({ options: [{ text: "", is_correct: true }, { text: "6", is_correct: false }] }))).toContain("Options cannot be empty.");
  });

  it("rejects unfinished AI scaffolds", () => {
    const errs = validateDraft(mc({ options: [{ text: "[Complete this option] A", is_correct: true }, { text: "B", is_correct: false }] }));
    expect(errs).toContain("Complete all placeholder options before saving.");
  });

  it("checks that fill-in-the-blank answer sets match the blanks in the stem", () => {
    const d = withTypeDefaults({ ...emptyDraft("fill_blank"), stem: "The capital is ____ and the river is ____." });
    expect(validateDraft({ ...d, answer_key: { blanks: [["Manila"]] } })).toContain("The stem has 2 blank(s) but 1 answer set(s) were provided.");
    expect(validateDraft({ ...d, answer_key: { blanks: [["Manila"], ["Pasig"]] } })).toEqual([]);
    expect(validateDraft({ ...d, stem: "No blanks here at all." })).toContain("Mark each blank in the stem with four underscores (____).");
  });

  it("validates matching, enumeration, identification and true/false keys", () => {
    const m = withTypeDefaults({ ...emptyDraft("matching"), stem: "Match the following." });
    expect(validateDraft({ ...m, answer_key: { pairs: [{ left: "a", right: "1" }, { left: "a", right: "2" }] } })).toContain("Matching items must be unique.");
    const e = withTypeDefaults({ ...emptyDraft("enumeration"), stem: "Enumerate the planets." });
    expect(validateDraft({ ...e, answer_key: { items: ["Mercury"] } })).toContain("Enumeration needs at least two expected items.");
    const i = withTypeDefaults({ ...emptyDraft("identification"), stem: "What organelle makes energy?" });
    expect(validateDraft({ ...i, answer_key: { acceptable: ["  "] } })).toContain("Provide at least one acceptable answer.");
    const tf = withTypeDefaults({ ...emptyDraft("true_false"), stem: "The sun is a star." });
    expect(validateDraft(tf)).toEqual([]);
  });

  it("requires named, positive rubric criteria for essays", () => {
    const essay = withTypeDefaults({ ...emptyDraft("essay"), stem: "Explain how pollution affects rivers.", points: 10 });
    expect(validateDraft(essay)).toEqual([]);
    const bad = { ...essay, answer_key: { ...essay.answer_key, rubric: [{ name: "", max_points: 5, levels: [] }, { name: "Clarity", max_points: 0, levels: [] }] } };
    expect(validateDraft(bad)).toEqual(expect.arrayContaining(["Rubric criterion 1 needs a name.", "Rubric criterion 'Clarity' needs positive points."]));
  });

  it("rejects non-positive points and very short stems", () => {
    expect(validateDraft(mc({ points: 0, stem: "Hm" }))).toEqual(expect.arrayContaining(["Points must be greater than zero.", "Question stem is too short."]));
  });
});

describe("withTypeDefaults / toPayload", () => {
  it("gives each type the answer-key shape the grading engine expects", () => {
    expect(withTypeDefaults(emptyDraft("true_false")).answer_key).toEqual({ value: true });
    expect(withTypeDefaults(emptyDraft("identification")).answer_key).toMatchObject({ acceptable: [""], case_sensitive: false });
    expect(withTypeDefaults(emptyDraft("essay")).answer_key.rubric.length).toBeGreaterThan(0);
    expect(withTypeDefaults(emptyDraft("multiple_choice")).options).toHaveLength(4);
  });

  it("drops options for open-ended types when building the API payload", () => {
    const p = toPayload({ ...withTypeDefaults({ ...emptyDraft("short_answer"), stem: "Define photosynthesis." }), options: [{ text: "stray", is_correct: false }] });
    expect(p.options).toEqual([]);
    expect(p.question_type).toBe("short_answer");
  });
});
