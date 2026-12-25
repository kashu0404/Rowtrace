"""Say what each kind of step does to the rows."""

from dataclasses import dataclass


@dataclass
class Effect:
    changes: list[str]  # any of "drops", "adds", "merges"; the page can turn these into icons
    text: str  # the same thing as a sentence


# "drops": a row we already had can disappear, because this side isn't protected.
# "adds": we can end up with more rows, because one row can match several.
# "merges": several rows can become one.
# {detail} is the SQL of the step.
EFFECTS = {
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
    "Semi join": Effect(["drops"], "Keeps only rows with a match on the other side."),
    "Anti join": Effect(["drops"], "Keeps only rows with no match on the other side."),
    "Filter": Effect(["drops"], "Keeps only rows where {detail}."),
    "Group": Effect(["merges"], "Merges rows into one for each {detail}."),
    "Group with subtotals": Effect(
        ["merges", "adds"], "Merges rows into one for each group in {detail}, and adds rows with subtotals."
    ),
    "Total": Effect(["merges"], "Merges all the rows into one, to work out {detail}."),
    "Group filter": Effect(["drops"], "Keeps only groups where {detail}."),
    "Distinct": Effect(["merges"], "Merges identical rows into one."),
    "Distinct on": Effect(["drops"], "Keeps only the first row for each {detail}."),
    "Limit": Effect(["drops"], "Keeps at most {detail}."),
    "Skip": Effect(["drops"], "Skips the first {detail}."),
    "Sample": Effect(["drops"], "Keeps a random sample of the rows."),
    "Union all": Effect(["adds"], "Puts the rows of {detail} together, and keeps repeated rows."),
    "Union": Effect(["adds", "merges"], "Puts the rows of {detail} together, and merges identical rows into one."),
    "Intersect": Effect(["drops", "merges"], "Keeps only rows that all {detail} have, once each."),
    "Intersect all": Effect(["drops"], "Keeps only rows that all {detail} have."),
    "Except": Effect(["drops", "merges"], "Keeps rows from the first query that no other query has, once each."),
    "Except all": Effect(["drops"], "Takes the other query's rows away from the first query's rows."),
    "Repeat": Effect(
        ["adds"],
        "Starts with the first query's rows, then runs the second again and again on what it just found, "
        "until there's nothing new.",
    ),
    "Look up": Effect([], "Runs another query to fill in a column. The rows stay the same."),
    "Unnest": Effect(["drops", "adds"], "Makes a row for each item in a list. A row with an empty list disappears."),
}


def explain(kind: str, detail: str) -> Effect:
    effect = EFFECTS.get(kind, Effect([], "Not explained yet."))
    text = effect.text.replace("{detail}", detail)
    if kind == "Limit" and "sorted by" not in detail:
        text += " Without ORDER BY, they could be any of the rows."
    return Effect(effect.changes, text)
