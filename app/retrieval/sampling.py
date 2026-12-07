"""Deterministic whole-passage sampling with a hard character budget."""
def spread_within_budget(rows, budget):
    eligible = [row for row in rows if 0 < len(row.text) <= budget]
    if not eligible:
        return []
    priorities = [0]
    if len(eligible) > 1:
        priorities.append(len(eligible)-1)
    intervals = [(0, len(eligible)-1)]
    while intervals:
        following = []
        for left, right in intervals:
            if right-left > 1:
                middle = (left+right)//2
                priorities.append(middle)
                following.extend([(left,middle),(middle,right)])
        intervals = following
    selected = []
    used = 0
    for index in priorities:
        row = eligible[index]
        if used + len(row.text) <= budget:
            selected.append(row)
            used += len(row.text)
    return sorted(selected, key=lambda row: row.ordinal)
