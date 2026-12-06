"""The remediation write token and the deployment switch that allows remediation (ADR-0012).

While ``BALUARTE_REMEDIATION_WRITES`` (environment only, default ``false``) is false no plan is
applied, whatever is stored. The token is separate from the label write token because restricting
visibility needs the Owner role, which label writes never should; only
``baluarte.remediation.execute`` decrypts it. Changes are audited without the token.
"""

from baluarte.configuration.write_tokens import WriteToken

REMEDIATION_WRITES = "BALUARTE_REMEDIATION_WRITES"
TOKEN = WriteToken(
    name="remediation_write_token", switch=REMEDIATION_WRITES, writes="remediation writes"
)
