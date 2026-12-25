"""Say what each kind of step does to the rows."""

from dataclasses import dataclass


@dataclass
class Effect:
    changes: list[str]  # any of "drops", "adds", "merges"; the page can turn these into icons
    text: str  # the same thing as a sentence


# "drops": a row we already had can disappear, because this side isn't protected.
# "adds": we can end up with more rows, because one row can match several.
JOIN_EFFECTS = {
    "Inner join": Effect(
        ["drops", "adds"],
        "Drops rows with no match on the other side. A row with several matches is repeated.",
    ),
    "Left join": Effect(
        ["adds"],
        "Keeps every row so far, matched or not. A row with several matches is repeated.",
    ),
    "Right join": Effect(
        ["drops", "adds"],
        "Drops rows so far with no match, but keeps every row of the joined table. "
        "A row with several matches is repeated.",
    ),
    "Full join": Effect(
        ["adds"],
        "Keeps every row from both sides, matched or not. A row with several matches is repeated.",
    ),
    "Cross join": Effect(["adds"], "Pairs every row with every row on the other side."),
}


def explain(kind: str, detail: str) -> Effect:
    if kind == "Filter":
        return Effect(["drops"], f"Keeps only rows where {detail}.")
    if kind == "Group":
        return Effect(["merges"], f"Merges rows into one for each {detail}.")
    return JOIN_EFFECTS.get(kind, Effect([], "Not explained yet."))
