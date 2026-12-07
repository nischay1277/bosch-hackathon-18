"""HealthApp (Android health app). `YYYYMMDD-HH:MM:SS:ms|component|pid|message`, no level.

Example: 20171223-22:15:29:606|Step_LSC|30002312|onStandStepChanged 3579
After New Year the date loses its zero padding: 201811-0:0:0:190 = 2018-01-01 00:00:00.190
"""
import re

from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="healthapp",
    pattern=re.compile(r"^(?P<ts>\d{6,8}-\d{1,2}:\d{1,2}:\d{1,2}:\d{1,3})\|(?P<component>[^|]*)\|(?P<pid>\d+)\|(?P<message>.*)$"),
    ts_format="%Y%m%d-%H:%M:%S:%f",
)
