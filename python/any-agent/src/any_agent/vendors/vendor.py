from any_agent._json import record


@record
class Vendor:
    name: str
    limit: tuple[str, ...] = ()
    credit: tuple[str, ...] = ()
    spend: tuple[str, ...] = ()
    login: tuple[str, ...] = ()
    network: tuple[str, ...] = ()
    bad_request: tuple[str, ...] = ()
