import re

STATUS_4XX_RE = re.compile(r'"status":\s*4(?!29)\d\d')
CODEX = (STATUS_4XX_RE.pattern, r"no rollout found for thread")
CLAUDE = (r"No conversation found with session ID",)
