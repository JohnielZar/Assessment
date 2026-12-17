/** Client-side mirror of the server password policy (the server remains authoritative). */
export function passwordProblems(pw: string): string[] {
  const problems: string[] = [];
  if (pw.length < 8) problems.push("at least 8 characters");
  if (pw.length > 128) problems.push("at most 128 characters");
  if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) problems.push("both letters and numbers");
  return problems;
}

export function validateNewPassword(pw: string, confirm: string): { password?: string; confirm?: string } {
  const out: { password?: string; confirm?: string } = {};
  const p = passwordProblems(pw);
  if (p.length) out.password = `Password needs ${p.join(", ")}.`;
  if (pw !== confirm) out.confirm = "Passwords do not match.";
  return out;
}
