def dice_for_cl(table: list[list[int]] | None, cl: int | None) -> dict[str, int] | None:
    if not table or not isinstance(cl, int):
        return None
    for low, high, count, sides in table:
        if low <= cl <= high:
            return {"count": count, "sides": sides}
    below = [row for row in table if row[1] < cl]
    row = below[-1] if below else table[0]
    return {"count": row[2], "sides": row[3]}
