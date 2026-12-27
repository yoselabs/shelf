from any_agent.vendors.vendor import Vendor

VENDOR = Vendor(
    name="openai",
    credit=(
        r"spend cap",
        r"insufficient_quota",
        r"exceeded your current quota",
        r"Quota exceeded\. Check your plan and billing details",
    ),
    bad_request=(r"invalid_request_error", r"invalid_json_schema", r"Invalid schema for response_format"),
)
