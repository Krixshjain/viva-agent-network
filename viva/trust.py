"""Reputation, 0 to 100. A pure function of the ledger: same record in, same score out.

    score = 100 x right / (right + 3 x wrong + 4)

right and wrong count checked questions, not opinions.
  * The 4 means a newcomer starts at 0 and has to earn its way up.
  * The 3 means one wrong answer costs as much as three right ones earn.
  * Only the latest 30 questions count, so an old good record cannot hide new bad work.
  * Stars from other agents are weighted by the reviewer's own score, and all stars
    together can never move the totals by more than 2 questions' worth.
"""

START = 4
WRONG_COST = 3
WINDOW = 30
STAR_LIMIT = 2


def parts(entries: list[dict], agent: str, skill: str | None = None) -> dict:
    """The numbers behind a score, so a person can see where it came from."""
    right = wrong = stars = 0.0
    room = WINDOW
    for entry in reversed(entries):
        data = entry["data"]
        if data.get("subject") != agent or (skill and data.get("skill") not in (skill, "conduct")):
            continue
        if entry["kind"] == "mark" and room > 0:
            count = data["right"] + data["wrong"]
            share = min(1.0, room / count) if count else 0
            right += data["right"] * data["weight"] * share
            wrong += data["wrong"] * share
            room -= count
        elif entry["kind"] == "review":
            stars += data["weight"] * (data["stars"] - 3) / 2
    stars = max(-STAR_LIMIT, min(STAR_LIMIT, stars))
    good = right + max(stars, 0)
    bad = WRONG_COST * wrong + max(-stars, 0)
    return {
        "right": round(right, 2),
        "wrong": round(wrong, 2),
        "stars": round(stars, 2),
        "score": round(100 * good / (good + bad + START)),
    }


def score(entries: list[dict], agent: str, skill: str | None = None) -> int:
    return parts(entries, agent, skill)["score"]
