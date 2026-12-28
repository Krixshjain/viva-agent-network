"""Maths questions with known answers.

The network uses these as its question bank (entrance tests and hidden check questions).
The offline writer agent uses the same templates. Each answer is known from how the question was
built. The solver never sees it and has to work the answer out from the text alone.
"""

import math
import random
import re
from fractions import Fraction

TOPICS = {
    "percentages": ["percent", "percentage", "percentages", "discount"],
    "ratio": ["ratio", "ratios", "proportion"],
    "simple_interest": ["simple interest", "interest"],
    "averages": ["average", "averages", "mean"],
    "linear_equations": ["linear equation", "linear equations", "equation", "equations", "algebra"],
    "area": ["area", "perimeter", "mensuration", "geometry"],
}

LARGEST_ANSWER = 1e12
MOST_QUESTIONS = 20  # in one task or one job

NAMES = ["Asha", "Ravi", "Meera", "Kabir", "Zoya", "Dev"]


def make(topic: str, rng: random.Random) -> dict:
    """One question as {"text", "topic", "answer"}."""
    text, answer = _MAKERS[topic](rng)
    return {"text": text, "topic": topic, "answer": answer}


def make_set(topics: dict[str, int], rng: random.Random) -> list[dict]:
    """Questions for {topic: how many}, with no repeats."""
    made, seen = [], set()
    for topic, count in topics.items():
        added = 0
        while added < count:
            question = make(topic, rng)
            if question["text"] not in seen:
                seen.add(question["text"])
                made.append(question)
                added += 1
    return made


def _percentages(rng):
    name = rng.choice(NAMES)
    pct = rng.choice([5, 10, 15, 20, 25, 30, 40])
    base = rng.randrange(2, 40) * 100
    if rng.random() < 0.5:
        return (
            f"A school bag is priced at ₹{base}. {name} gets a discount of {pct}%. How many rupees does {name} pay?",
            base * (100 - pct) / 100,
        )
    return (f"{name} scored {pct * base // 100} marks out of a total of {base}. What percentage did {name} score?", pct)


def _ratio(rng):
    a, b = rng.sample(range(2, 10), 2)
    unit = rng.randrange(3, 30)
    if rng.random() < 0.5:
        return (
            f"₹{(a + b) * unit} is shared between two friends in the ratio {a}:{b}. "
            f"How many rupees does the first friend get?",
            a * unit,
        )
    return (
        f"The ratio of boys to girls in a class is {a}:{b}. There are {a * unit} boys. How many girls are there?",
        b * unit,
    )


def _simple_interest(rng):
    principal, rate, years = rng.randrange(5, 60) * 100, rng.randrange(3, 13), rng.randrange(2, 7)
    interest = principal * rate * years / 100
    if rng.random() < 0.5:
        return (f"Find the simple interest in rupees on ₹{principal} at {rate}% per year for {years} years.", interest)
    return (
        f"₹{principal} is lent at {rate}% simple interest per year. "
        f"What total amount in rupees is due after {years} years?",
        principal + interest,
    )


def _averages(rng):
    mean = rng.randrange(20, 80)
    if rng.random() < 0.5:
        gaps = [rng.randrange(1, 9), rng.randrange(10, 18)]
        numbers = [mean - gaps[0], mean + gaps[0], mean - gaps[1], mean + gaps[1], mean]
        rng.shuffle(numbers)
        return f"Find the average of {', '.join(map(str, numbers))}.", mean
    shift, last = rng.randrange(1, 6), 0
    last = mean + 5 * shift
    return (
        f"The average of 4 test scores is {mean}. After a fifth test the average becomes {mean + shift}. "
        f"What was the fifth score?",
        last,
    )


def _linear_equations(rng):
    x, a, b = rng.randrange(2, 20), rng.randrange(2, 12), rng.randrange(1, 30)
    if rng.random() < 0.5:
        return f"Solve for x: {a}x + {b} = {a * x + b}", x
    c = rng.randrange(1, a)
    return f"Solve for x: {a}x - {b} = {c}x + {(a - c) * x - b}", x


def _area(rng):
    length, width = rng.randrange(8, 40), rng.randrange(3, 20)
    if rng.random() < 0.5:
        return (
            f"A rectangular garden is {length} m long and {width} m wide. What is its area in square metres?",
            length * width,
        )
    return (
        f"A rectangle has a perimeter of {2 * (length + width)} cm and a length of {length} cm. "
        f"What is its area in square centimetres?",
        length * width,
    )


_MAKERS = {
    "percentages": _percentages,
    "ratio": _ratio,
    "simple_interest": _simple_interest,
    "averages": _averages,
    "linear_equations": _linear_equations,
    "area": _area,
}


# Briefs whose correct plan is known, for the lead agent's entrance test.
BRIEFS = [
    ("Class 7 worksheet with 6 questions on percentages and simple interest", 6, {"percentages", "simple_interest"}),
    ("Please make 4 ratio questions for class 6", 4, {"ratio"}),
    (
        "A class 8 revision sheet: linear equations, averages and area, 9 questions",
        9,
        {"linear_equations", "averages", "area"},
    ),
    ("I need 5 questions about averages for my grade 7 students", 5, {"averages"}),
]


def as_number(value) -> float | None:
    """'₹1,250.50', '15%' and '3/4' all become plain numbers. Anything unclear becomes None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            number = float(value)
        else:
            found = re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", str(value).replace(",", ""))
            number = float(Fraction(found[0])) if len(found) == 1 else math.nan
    except (ValueError, ArithmeticError):
        return None
    return number if math.isfinite(number) and abs(number) < LARGEST_ANSWER else None


def same_answer(a, b) -> bool:
    a, b = as_number(a), as_number(b)
    return a is not None and b is not None and abs(a - b) < 0.01
