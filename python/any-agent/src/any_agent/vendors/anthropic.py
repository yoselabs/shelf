from any_agent.vendors.vendor import Vendor

VENDOR = Vendor(
    name="anthropic",
    limit=(r"credit balance",),
    credit=(r"credit balance",),
    login=(r"please (run|use) [`'\"]?\S*\s*login", r"oauth session expired", r"failed to authenticate"),
    bad_request=(r"invalid_request_error",),
)
