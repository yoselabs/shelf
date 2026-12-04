"""Token and request counts of one run, typed. Unknown is not zero: a count the harness did not report is None, never 0."""

from any_agent._json import Json, mutable, opt_int, record


def count(x: Json) -> int | None:
    """A reported nonnegative count, else unknown."""
    n = opt_int(x)
    return n if n is not None and n >= 0 else None


@record
class Usage:
    """What a harness reported for a run: this run's tokens (`input`, `cached` the part of it served from cache, `output`, `reasoning`
    the part of `output` spent thinking), the `requests` made (one model request and its reply each), `cumulative` the thread's
    running total on a resumed session, and `incomplete` when the run ended with a request in flight, so its usage is not all in."""

    input: int | None = None
    cached: int | None = None
    output: int | None = None
    reasoning: int | None = None
    requests: int | None = None
    cumulative: "Usage | None" = None
    incomplete: bool | None = None

    @property
    def counted(self) -> bool:
        """Whether any token count is known."""
        return any(n is not None for n in (self.input, self.cached, self.output, self.reasoning))


def usage_of(res: dict[str, Json]) -> Usage | None:
    """Read `Summary.res` (`tokens`, `cumulative`, `requests`, `usage_incomplete`); None when it reports no usage at all."""
    tokens, cumulative = _tokens(res.get("tokens")), _tokens(res.get("cumulative"))
    requests = count(res.get("requests"))
    incomplete = res.get("usage_incomplete")
    incomplete = incomplete if isinstance(incomplete, bool) else None
    if tokens is None and cumulative is None and requests is None:
        return None
    base = tokens or Usage()
    return Usage(
        input=base.input,
        cached=base.cached,
        output=base.output,
        reasoning=base.reasoning,
        requests=requests,
        cumulative=cumulative,
        incomplete=incomplete,
    )


def _tokens(x: Json) -> Usage | None:
    if not isinstance(x, dict):
        return None
    u = Usage(input=count(x.get("in")), cached=count(x.get("cached")), output=count(x.get("out")), reasoning=count(x.get("reasoning")))
    return u if u.counted else None
