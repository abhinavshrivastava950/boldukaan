"""Helpers for declaring compact, auditable cardinal-number tables."""


def cardinals(rows):
    return {spelling: str(value)
            for value, row in enumerate(rows.split())
            for spelling in row.split("|")}


def decimal_cardinals(units, tens, stems, hundred, *, eleven=None):
    """Build 0–100 from units, decade forms and their compound stems.

    Spellings at each position are paired across scripts. Underscores mark
    word boundaries in the Roman variants of compounds.
    """
    units, tens, stems = (row.split() for row in (units, tens, stems))
    numbers = cardinals(" ".join(units))
    for decade, (ten, stem) in enumerate(zip(tens, stems, strict=True), 1):
        numbers.update((word, str(decade * 10)) for word in ten.split("|"))
        for one, unit in enumerate(units[1:], 1):
            parts = eleven.split()[one - 1] if decade == 1 and eleven else None
            if parts:
                variants = parts.split("|")
            else:
                variants = [prefix + ending for prefix, ending in
                            zip(stem.split("|"), unit.split("|"), strict=True)]
            numbers.update((word.replace("_", " "), str(decade * 10 + one)) for word in variants)
    numbers.update((word, "100") for word in hundred.split("|"))
    return numbers
