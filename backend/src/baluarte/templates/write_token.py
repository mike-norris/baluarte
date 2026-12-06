"""The template write token and the deployment switch that allows applying change sets
(docs/CONFIGURATION_TEMPLATES.md#execution).

While ``BALUARTE_TEMPLATE_WRITES`` (environment only, default ``false``) is false no change set is
applied, continued or rolled back, whatever is stored. The token is separate from the other
tokens because a change set can widen visibility or remove a protection, which they never can;
only ``baluarte.templates.execute`` decrypts it. Changes are audited without the token.
"""

from baluarte.configuration.write_tokens import WriteToken

TEMPLATE_WRITES = "BALUARTE_TEMPLATE_WRITES"
TOKEN = WriteToken(name="template_write_token", switch=TEMPLATE_WRITES, writes="template writes")
