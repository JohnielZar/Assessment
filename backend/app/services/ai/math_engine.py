"""Procedural mathematics item generator (no AI required).

Every problem is computed, so answer keys are correct by construction. Distractors are
derived from documented misconceptions so they are plausible and diagnostically useful.
"""
from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

Number = int | float | Fraction | str


def fmt(x: Number) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, Fraction):
        if x.denominator == 1:
            return str(x.numerator)
        return f"{x.numerator}/{x.denominator}"
    if isinstance(x, float):
        if abs(x - round(x)) < 1e-9:
            return str(int(round(x)))
        return f"{x:.2f}".rstrip("0").rstrip(".")
    return str(x)


def paren(x: Number) -> str:
    s = fmt(x)
    return f"({s})" if s.startswith("-") else s


def alternates(x: Number) -> list[str]:
    """Accepted written forms of a numeric answer."""
    out = [fmt(x)]
    if isinstance(x, Fraction) and x.denominator != 1:
        dec = x.numerator / x.denominator
        if abs(round(dec, 4) - dec) < 1e-12:
            out.append(fmt(round(dec, 4)))
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        out.append(fmt(float(x)))
    return list(dict.fromkeys(out))


@dataclass
class MathProblem:
    expression: str
    question: str
    answer: Number
    explanation: str
    distractors: list[tuple[Number, str]] = field(default_factory=list)
    word_question: str | None = None
    word_explanation: str | None = None
    skill: str = ""
    word_answer: Number | None = None

    @property
    def word_value(self) -> Number:
        return self.answer if self.word_answer is None else self.word_answer


def _finalize(p: MathProblem, rng: random.Random) -> MathProblem:
    seen = {fmt(p.answer)}
    clean: list[tuple[Number, str]] = []
    for value, why in p.distractors:
        key = fmt(value)
        if key not in seen:
            seen.add(key)
            clean.append((value, why))
    step = 1
    while len(clean) < 3:
        if isinstance(p.answer, str):
            candidate: Number = f"{p.answer} + {step}"
        elif isinstance(p.answer, Fraction):
            candidate = p.answer + Fraction(step, p.answer.denominator)
        else:
            candidate = p.answer + step * rng.choice([1, -1])
        if fmt(candidate) not in seen:
            seen.add(fmt(candidate))
            clean.append((candidate, "Made a computation slip"))
        step += 1
    p.distractors = clean[:3]
    return p


def _nz(rng: random.Random, lo: int, hi: int, exclude: tuple[int, ...] = (0,)) -> int:
    while True:
        v = rng.randint(lo, hi)
        if v not in exclude:
            return v


# ------------------------------------------------------------------ topics
def integers(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        a, b = rng.randint(-20, -2), rng.randint(2, 20)
        ans = a + b
        expr = f"{paren(a)} + {b}"
        big, small = max(abs(a), b), min(abs(a), b)
        p = MathProblem(
            expr, f"What is the value of {expr}?", ans,
            f"Adding integers with unlike signs: subtract the absolute values ({big} - {small} = {abs(ans)}) and "
            f"keep the sign of the number with the larger absolute value. So {expr} = {ans}.",
            [(-ans, "Applied the wrong sign to the result"), (a - b, "Subtracted instead of adding"),
             (abs(a) + b, "Ignored the negative sign")],
            f"A diver is {abs(a)} meters below sea level (written as {a} m). She swims up {b} meters. "
            f"What is her new position relative to sea level, in meters?",
            word_explanation=(f"Start at {a} m and add {b} m: {expr} = {ans}. "
                              + ("She is back at sea level." if ans == 0 else
                                 f"She is {abs(ans)} m {'below' if ans < 0 else 'above'} sea level.")),
            skill="adding integers",
        )
    elif d == "moderate":
        a, b = rng.randint(-12, -2), _nz(rng, -12, 12, (0, 1, -1))
        ans = a * b
        expr = f"{paren(a)} × {paren(b)}"
        p = MathProblem(
            expr, f"What is the product {expr}?", ans,
            f"Multiply the absolute values ({abs(a)} × {abs(b)} = {abs(ans)}). The product of two integers with "
            f"{'the same' if (a < 0) == (b < 0) else 'different'} signs is {'positive' if ans > 0 else 'negative'}, "
            f"so {expr} = {ans}.",
            [(-ans, "Used the wrong sign rule for multiplication"), (a + b, "Added instead of multiplying"),
             (a - b, "Subtracted instead of multiplying")],
            f"The water level of a dam drops {abs(a)} centimeters each day during summer. "
            f"What is the total change in the water level after {abs(b)} days, in centimeters?",
            skill="multiplying integers",
            word_answer=a * abs(b),
            word_explanation=(f"A drop is a negative change of {a} cm per day. Over {abs(b)} days the change is "
                              f"{paren(a)} × {abs(b)} = {a * abs(b)} cm, so the water level is {abs(a * b)} cm lower."),
        )
    else:
        a, b, c = rng.randint(-10, 10), rng.randint(-15, -2), _nz(rng, -6, 6, (0, 1))
        ans = (a - b) * c
        expr = f"({a} - {paren(b)}) × {paren(c)}"
        p = MathProblem(
            expr, f"Evaluate {expr}.", ans,
            f"Work inside the parentheses first: {a} - {paren(b)} = {a} + {abs(b)} = {a - b}. "
            f"Then multiply: {a - b} × {paren(c)} = {ans}.",
            [((a + b) * c, "Treated subtracting a negative number as subtracting a positive number"),
             (-ans, "Applied the wrong sign rule when multiplying"),
             (a - b * c, "Ignored the parentheses (order of operations)")],
            skill="order of operations with integers",
        )
    return _finalize(p, rng)


def fractions(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        b = rng.randint(5, 12)
        a, c = rng.randint(1, b - 2), 1
        c = rng.randint(1, b - a - 1) if b - a - 1 >= 1 else 1
        ans = Fraction(a + c, b)
        expr = f"{a}/{b} + {c}/{b}"
        p = MathProblem(
            expr, f"What is {expr}? Express your answer in lowest terms.", ans,
            f"The denominators are the same, so add the numerators: {a} + {c} = {a + c}. "
            f"The sum is {a + c}/{b}" + (f", which simplifies to {fmt(ans)}." if fmt(ans) != f"{a + c}/{b}" else "."),
            [(Fraction(a + c, 2 * b), "Added the denominators as well as the numerators"),
             (Fraction(abs(a - c) or 1, b), "Subtracted instead of adding"),
             (Fraction(a * c, b), "Multiplied the numerators")],
            f"Lito painted {a}/{b} of a fence in the morning and {c}/{b} of it in the afternoon. "
            f"What fraction of the fence did he paint in all?",
            skill="adding similar fractions",
        )
    elif d == "moderate":
        b, dd = rng.sample([2, 3, 4, 5, 6, 8], 2)
        a, c = rng.randint(1, b - 1), rng.randint(1, dd - 1)
        ans = Fraction(a, b) + Fraction(c, dd)
        expr = f"{a}/{b} + {c}/{dd}"
        p = MathProblem(
            expr, f"What is {expr}? Express your answer in lowest terms.", ans,
            f"Rewrite with a common denominator: {fmt(Fraction(a, b))} + {fmt(Fraction(c, dd))} = {fmt(ans)}.",
            [(Fraction(a + c, b + dd), "Added numerators and denominators separately"),
             (Fraction(a + c, b * dd), "Used a common denominator without renaming the numerators"),
             (Fraction(a * c, b * dd), "Multiplied instead of adding")],
            f"Mia used {a}/{b} kilogram of sugar for leche flan and {c}/{dd} kilogram for polvoron. "
            f"How many kilograms of sugar did she use altogether?",
            skill="adding dissimilar fractions",
        )
    else:
        a, b = rng.randint(1, 5), rng.randint(2, 9)
        c, dd = rng.randint(1, 5), rng.randint(2, 9)
        if Fraction(a, b) == Fraction(c, dd):
            c += 1
        ans = Fraction(a, b) / Fraction(c, dd)
        expr = f"{a}/{b} ÷ {c}/{dd}"
        p = MathProblem(
            expr, f"What is {expr}? Express your answer in lowest terms.", ans,
            f"Dividing by a fraction is multiplying by its reciprocal: {a}/{b} × {dd}/{c} = {fmt(ans)}.",
            [(Fraction(a, b) * Fraction(c, dd), "Multiplied without taking the reciprocal"),
             (Fraction(b, a) * Fraction(c, dd), "Took the reciprocal of the dividend instead of the divisor"),
             (1 / ans if ans != 0 else Fraction(1, 2), "Inverted the final answer")],
            skill="dividing fractions",
        )
    return _finalize(p, rng)


def decimals(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        a, b = round(rng.uniform(1, 50), 1), round(rng.uniform(1, 50), 1)
        ans = round(a + b, 1)
        expr = f"{fmt(a)} + {fmt(b)}"
        p = MathProblem(expr, f"What is {expr}?", ans,
                        f"Line up the decimal points and add: {expr} = {fmt(ans)}.",
                        [(round(ans * 10, 1), "Misplaced the decimal point"), (round(ans / 10, 2), "Misplaced the decimal point"),
                         (round(ans + 1, 1), "Made an error when regrouping")],
                        f"A jeepney ride costs ₱{fmt(a)} and a tricycle ride costs ₱{fmt(b)}. How much is the total fare in pesos?",
                        skill="adding decimals")
    elif d == "moderate":
        a, b = round(rng.uniform(1, 20), 1), rng.randint(3, 12)
        ans = round(a * b, 1)
        expr = f"{fmt(a)} × {b}"
        p = MathProblem(expr, f"What is {expr}?", ans,
                        f"Multiply as whole numbers, then place the decimal point one place from the right: {expr} = {fmt(ans)}.",
                        [(round(ans * 10, 1), "Forgot to place the decimal point"), (round(ans / 10, 2), "Moved the decimal point too far"),
                         (round(a + b, 1), "Added instead of multiplying")],
                        f"One meter of ribbon costs ₱{fmt(a)}. How much do {b} meters cost, in pesos?",
                        skill="multiplying decimals")
    else:
        b = rng.randint(2, 9)
        q = round(rng.uniform(1, 30), 1)
        a = round(q * b, 1)
        expr = f"{fmt(a)} ÷ {b}"
        p = MathProblem(expr, f"What is {expr}?", q,
                        f"Divide and keep the decimal point aligned in the quotient: {expr} = {fmt(q)}.",
                        [(round(q * 10, 1), "Ignored the decimal point in the dividend"), (round(q / 10, 2), "Misplaced the decimal point"),
                         (round(a * b, 1), "Multiplied instead of dividing")],
                        f"A {fmt(a)}-meter rope is cut into {b} equal pieces. How long is each piece, in meters?",
                        skill="dividing decimals")
    return _finalize(p, rng)


def percent(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        pct, n = rng.choice([10, 20, 25, 50, 75]), rng.choice(range(40, 401, 20))
        ans = n * pct / 100
        expr = f"{pct}% of {n}"
        p = MathProblem(expr, f"What is {expr}?", ans,
                        f"Convert the percent to a decimal and multiply: {pct / 100} × {n} = {fmt(ans)}.",
                        [(n * pct, "Forgot to divide by 100"), (n - ans, "Found the remaining part instead"),
                         (n / pct if n % pct == 0 else pct, "Divided instead of multiplying")],
                        f"A class of {n} learners voted, and {pct}% chose to plant vegetables in the school garden. "
                        f"How many learners chose vegetables?", skill="finding the percentage")
    elif d == "moderate":
        price, pct = rng.choice(range(200, 2001, 50)), rng.choice([10, 15, 20, 25, 30])
        ans = price * (100 - pct) / 100
        expr = f"₱{price} less {pct}%"
        p = MathProblem(expr, f"A bag costs ₱{price}. It is on sale at {pct}% off. What is the sale price in pesos?", ans,
                        f"Discount = {pct}% × ₱{price} = ₱{fmt(price * pct / 100)}. Sale price = ₱{price} - ₱{fmt(price * pct / 100)} = ₱{fmt(ans)}.",
                        [(price * pct / 100, "Gave the discount instead of the sale price"), (price - pct, "Subtracted the percent as pesos"),
                         (price * (100 + pct) / 100, "Added the discount instead of subtracting")],
                        skill="solving discount problems")
        p.word_question = p.question
    else:
        pct, base = rng.choice([20, 25, 40, 50]), rng.choice(range(20, 201, 20))
        k = base * pct / 100
        expr = f"{pct}% of what number is {fmt(k)}"
        p = MathProblem(expr, f"{fmt(k)} is {pct}% of what number?", base,
                        f"Let n be the number: {pct / 100} × n = {fmt(k)}, so n = {fmt(k)} ÷ {pct / 100} = {base}.",
                        [(k * pct / 100, "Multiplied by the percent instead of dividing"), (k + pct, "Added the percent to the part"),
                         (k * pct, "Multiplied without converting the percent")],
                        f"Rosa saved ₱{fmt(k)}, which is {pct}% of her monthly allowance. How much is her monthly allowance in pesos?",
                        skill="finding the base")
    return _finalize(p, rng)


def equations(d: str, rng: random.Random) -> MathProblem:
    x = rng.randint(-9, 12)
    if d == "easy":
        a = _nz(rng, 2, 15)
        b = x + a
        expr = f"x + {a} = {b}"
        p = MathProblem(expr, f"Solve for x: {expr}", x,
                        f"Subtract {a} from both sides: x = {b} - {a} = {x}.",
                        [(b + a, "Added instead of using the inverse operation"), (-x if x else 1, "Made a sign error"),
                         (b, "Did not isolate the variable")], skill="solving one-step equations")
    elif d == "moderate":
        a, b = rng.randint(2, 9), _nz(rng, -15, 15)
        c = a * x + b
        expr = f"{a}x {'+' if b > 0 else '-'} {abs(b)} = {c}"
        p = MathProblem(expr, f"Solve for x: {expr}", x,
                        f"{'Subtract' if b > 0 else 'Add'} {abs(b)} on both sides: {a}x = {c - b}. Divide both sides by {a}: x = {x}.",
                        [(c - b, "Forgot to divide by the coefficient"),
                         (Fraction(c + b, a) if (c + b) % a else (c + b) // a, "Used the wrong inverse operation for the constant"),
                         (-x if x else 2, "Made a sign error")], skill="solving two-step equations")
    else:
        a, b = rng.randint(2, 6), _nz(rng, -8, 8)
        c = a * (x + b)
        expr = f"{a}(x {'+' if b > 0 else '-'} {abs(b)}) = {c}"
        p = MathProblem(expr, f"Solve for x: {expr}", x,
                        f"Divide both sides by {a}: x {'+' if b > 0 else '-'} {abs(b)} = {c // a}. Then x = {c // a} {'-' if b > 0 else '+'} {abs(b)} = {x}.",
                        [(Fraction(c, a), "Forgot to undo the constant inside the parentheses"),
                         (c // a + b, "Used the wrong operation to isolate x"),
                         (c - b, "Ignored the coefficient outside the parentheses")], skill="solving equations with parentheses")
    return _finalize(p, rng)


def area(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        length, w = rng.randint(4, 20), rng.randint(2, 12)
        ans = length * w
        p = MathProblem(f"area of a {length} m × {w} m rectangle",
                        f"What is the area of a rectangle that is {length} meters long and {w} meters wide (in square meters)?", ans,
                        f"Area of a rectangle = length × width = {length} × {w} = {ans} square meters.",
                        [(2 * (length + w), "Computed the perimeter instead of the area"), (length + w, "Added the dimensions"),
                         (2 * length * w, "Doubled the product")],
                        f"A classroom floor is {length} m long and {w} m wide. How many square meters of tiles are needed to cover it?",
                        skill="area of rectangles")
    elif d == "moderate":
        length, w = rng.randint(5, 30), rng.randint(3, 20)
        ans = 2 * (length + w)
        p = MathProblem(f"perimeter of a {length} m × {w} m rectangle",
                        f"What is the perimeter of a rectangle that is {length} meters long and {w} meters wide (in meters)?", ans,
                        f"Perimeter = 2 × (length + width) = 2 × ({length} + {w}) = {ans} meters.",
                        [(length * w, "Computed the area instead of the perimeter"), (length + w, "Added only two sides"),
                         (2 * length + w, "Counted one width only")],
                        f"Mang Tonyo will fence a rectangular garden {length} m long and {w} m wide. How many meters of fencing does he need?",
                        skill="perimeter of rectangles")
    else:
        b, h = rng.randint(4, 24), rng.randint(3, 20)
        if (b * h) % 2:
            b += 1
        ans = b * h // 2
        p = MathProblem(f"area of a triangle with base {b} cm and height {h} cm",
                        f"What is the area of a triangle with a base of {b} cm and a height of {h} cm (in square centimeters)?", ans,
                        f"Area of a triangle = ½ × base × height = ½ × {b} × {h} = {ans} square centimeters.",
                        [(b * h, "Forgot to multiply by one-half"), (b + h, "Added the base and height"),
                         (Fraction(b * h, 4), "Divided by 4 instead of 2")],
                        f"A triangular banderitas flag has a base of {b} cm and a height of {h} cm. What is its area in square centimeters?",
                        skill="area of triangles")
    return _finalize(p, rng)


def ratio(d: str, rng: random.Random) -> MathProblem:
    from math import gcd

    a, b = rng.sample(range(2, 9), 2)
    while gcd(a, b) != 1:
        a, b = rng.sample(range(2, 9), 2)
    k = rng.randint(2, 8 if d != "difficult" else 15)
    n = a * k
    ans = b * k
    p = MathProblem(f"ratio {a}:{b}",
                    f"The ratio of boys to girls in a club is {a}:{b}. If there are {n} boys, how many girls are there?", ans,
                    f"Each ratio part represents {n} ÷ {a} = {k} members, so the number of girls = {b} × {k} = {ans}.",
                    [(n + (b - a), "Added the difference of the ratio terms"),
                     (Fraction(n * a, b) if (n * a) % b else n * a // b, "Inverted the ratio"),
                     ((a + b) * k, "Found the total number of members")],
                    f"In a recipe, the ratio of rice to water is {a}:{b} cups. If Nanay uses {n} cups of rice, how many cups of water are needed?",
                    word_explanation=f"Each ratio part represents {n} ÷ {a} = {k} cups, so the water needed = {b} × {k} = {ans} cups.",
                    skill="solving ratio problems")
    return _finalize(p, rng)


def exponents(d: str, rng: random.Random) -> MathProblem:
    if d == "easy":
        a, n = rng.randint(2, 9), rng.randint(2, 3)
        ans = a**n
        p = MathProblem(f"{a}^{n}", f"What is the value of {a}^{n}?", ans,
                        f"{a}^{n} means {' × '.join([str(a)] * n)} = {ans}.",
                        [(a * n, "Multiplied the base by the exponent"), (a + n, "Added the base and the exponent"),
                         (a ** (n - 1), "Multiplied one factor too few")], skill="evaluating powers")
    elif d == "moderate":
        m, n = rng.randint(2, 7), rng.randint(2, 7)
        ans = f"x^{m + n}"
        p = MathProblem(f"x^{m} · x^{n}", f"Simplify x^{m} · x^{n}.", ans,
                        f"When multiplying powers with the same base, add the exponents: x^{m} · x^{n} = x^({m}+{n}) = x^{m + n}.",
                        [(f"x^{m * n}", "Multiplied the exponents"), (f"2x^{m + n}", "Added the bases"),
                         (f"x^{abs(m - n) or 1}", "Subtracted the exponents")], skill="product rule of exponents")
    else:
        m, n = rng.randint(2, 5), rng.randint(2, 4)
        ans = f"x^{m * n}"
        p = MathProblem(f"(x^{m})^{n}", f"Simplify (x^{m})^{n}.", ans,
                        f"A power raised to a power: multiply the exponents. (x^{m})^{n} = x^({m}×{n}) = x^{m * n}.",
                        [(f"x^{m + n}", "Added the exponents"), (f"x^{m ** n}", "Raised the exponent to a power"),
                         (f"{n}x^{m}", "Multiplied the expression by the outer exponent")], skill="power rule of exponents")
    return _finalize(p, rng)


def statistics(d: str, rng: random.Random) -> MathProblem:
    count = 5 if d != "difficult" else 6
    while True:
        data = [rng.randint(70, 99) for _ in range(count)]
        if sum(data) % count == 0 and len(set(data)) > 2:
            break
    s = sorted(data)
    mean = sum(data) // count
    listing = ", ".join(map(str, data))
    if d == "moderate":
        median = s[len(s) // 2]
        p = MathProblem(f"median of {listing}", f"What is the median of the scores {listing}?", median,
                        f"Arrange in order: {', '.join(map(str, s))}. The middle value is {median}.",
                        [(mean, "Computed the mean instead of the median"), (data[len(data) // 2], "Took the middle value without sorting"),
                         (s[-1] - s[0], "Computed the range")], skill="finding the median")
    else:
        p = MathProblem(f"mean of {listing}", f"What is the mean of the scores {listing}?", mean,
                        f"Add the scores ({sum(data)}) and divide by the number of scores ({count}): {sum(data)} ÷ {count} = {mean}.",
                        [(s[len(s) // 2] if s[len(s) // 2] != mean else mean + 1, "Gave the median instead of the mean"),
                         (sum(data), "Forgot to divide by the number of scores"), (s[-1] - s[0], "Computed the range")],
                        f"The quiz scores of {count} learners in a group are {listing}. What is their mean (average) score?",
                        skill="finding the mean")
    return _finalize(p, rng)


TOPICS: dict[str, tuple[list[str], Callable[[str, random.Random], MathProblem], str]] = {
    "fractions": (["fraction"], fractions, "fractions"),
    "decimals": (["decimal"], decimals, "decimals"),
    "percent": (["percent", "discount", "interest", "%"], percent, "percent"),
    "equations": (["equation", "linear", "solve for", "variable", "algebra", "inequalit"], equations, "linear equations"),
    "area": (["area", "perimeter", "rectangle", "triangle", "measurement", "geometry"], area, "area and perimeter"),
    "ratio": (["ratio", "proportion", "rate"], ratio, "ratio and proportion"),
    "exponents": (["exponent", "power", "scientific notation", "laws of"], exponents, "exponents"),
    "statistics": (["mean", "median", "mode", "statistic", "data", "average"], statistics, "statistics"),
    "integers": (["integer", "negative", "signed", "positive and negative"], integers, "integers"),
}


def detect_topic(text: str) -> str:
    """Pick the topic whose keywords match the most words in the competency (word starts, not substrings:
    "operations" must not match "ratio"). Ties go to the topic listed first."""
    t = (text or "").lower()
    best, best_hits = "integers", 0
    for name, (keywords, _, _) in TOPICS.items():
        hits = sum(1 for k in keywords if (k in t if not k[0].isalnum() else re.search(r"\b" + re.escape(k), t)))
        if hits > best_hits:
            best, best_hits = name, hits
    return best


def is_math_subject(subject_name: str | None) -> bool:
    s = (subject_name or "").lower()
    return "math" in s or "matematika" in s


def make_problem(topic: str, difficulty: str, rng: random.Random) -> MathProblem:
    return TOPICS.get(topic, TOPICS["integers"])[1](difficulty, rng)


def topic_label(topic: str) -> str:
    return TOPICS.get(topic, TOPICS["integers"])[2]


def factor_enumeration(difficulty: str, rng: random.Random) -> dict[str, Any]:
    if difficulty == "easy":
        k = rng.randint(3, 9)
        items = [str(k * i) for i in range(1, 5)]
        return {"stem": f"List the first four multiples of {k}.", "items": items, "ordered": False,
                "explanation": f"Multiply {k} by 1, 2, 3 and 4: {', '.join(items)}."}
    n = rng.choice([12, 18, 20, 24, 28, 30, 36, 40] if difficulty == "moderate" else [36, 42, 48, 60, 72])
    factors = [str(i) for i in range(1, n + 1) if n % i == 0]
    return {"stem": f"Enumerate all the factors of {n}.", "items": factors, "ordered": False,
            "explanation": f"The factors of {n} are the whole numbers that divide it exactly: {', '.join(factors)}."}
