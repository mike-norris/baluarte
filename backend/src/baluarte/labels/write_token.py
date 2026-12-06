"""The label write token and the deployment switch that allows label writes (ADR-0009).

While ``BALUARTE_LABEL_WRITES`` (environment only, default ``false``) is false no label plan is
applied, whatever is stored. Only the label and issue plan appliers decrypt the token. Changes are
audited without the token.
"""

from baluarte.configuration.write_tokens import TokenInvalid, TokenStatus, WriteToken, checked

__all__ = [
    "LABEL_WRITES",
    "TOKEN",
    "TokenInvalid",
    "TokenStatus",
    "check",
    "checked",
    "load",
    "remove",
    "save",
    "status",
    "writes_enabled",
]

LABEL_WRITES = "BALUARTE_LABEL_WRITES"
TOKEN = WriteToken(name="label_write_token", switch=LABEL_WRITES, writes="label writes")

writes_enabled = TOKEN.writes_enabled
status = TOKEN.status
check = TOKEN.check
save = TOKEN.save
remove = TOKEN.remove
load = TOKEN.load
