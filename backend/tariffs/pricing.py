from decimal import Decimal, ROUND_HALF_UP


def quote(start, end, versions):
    """Расчёт по опубликованным версиям, отобранным для одного ресурса."""
    edges = {start, end}
    for t in versions:
        edges.update(x for x in (t.valid_from, t.valid_until) if start < x < end)
    edges = sorted(edges)
    parts = []
    for left, right in zip(edges, edges[1:]):
        rate = max((t for t in versions if t.valid_from <= left and right <= t.valid_until),
                   key=lambda t: t.published_at, default=None)
        if rate is None:
            return []
        if parts and parts[-1]["rate"].pk == rate.pk:
            parts[-1]["end"] = right
        else:
            parts.append(dict(start=left, end=right, rate=rate))
    for part in parts:
        seconds = Decimal(str((part["end"] - part["start"]).total_seconds()))
        part["price"] = (seconds * part["rate"].hourly_rate / 3600).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    return parts
