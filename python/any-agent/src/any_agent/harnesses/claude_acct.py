from any_agent._json import Json, num, obj

SUBSCRIPTION_TTL_S = 3600


def acct_of(u: dict[str, Json] | None, cost: Json) -> dict[str, Json] | None:
    paid = float(cost) if isinstance(cost, int | float) else None
    if not u and paid is None:
        return None
    u = u or {}
    by_ttl = obj(u.get("cache_creation"))
    a: dict[str, Json] = {
        "in_fresh": num(u.get("input_tokens")),
        "cache_read": num(u.get("cache_read_input_tokens")),
        "cache_write": num(u.get("cache_creation_input_tokens")),
        "out": num(u.get("output_tokens")),
        "cost_usd": paid,
        "cost_source": "unknown" if paid is None else "harness",
        "accounting": "estimated" if paid is not None else "unknown",
        "ttl_s": SUBSCRIPTION_TTL_S,
        "ttl_source": "vendor_default",
    }
    if by_ttl:
        a["cache_write_by_ttl"] = {"5m": num(by_ttl.get("ephemeral_5m_input_tokens")), "1h": num(by_ttl.get("ephemeral_1h_input_tokens"))}
    return a
