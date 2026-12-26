from any_agent.vendors.vendor import Vendor

VENDOR = Vendor(
    name="openai",
    bad_request=(r"invalid_request_error", r"invalid_json_schema", r"Invalid schema for response_format"),
)
