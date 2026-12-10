"""Generate a self-contained offline dashboard from the exact tested detector."""
import json
from pathlib import Path
from guard import synthetic

HERE = Path(__file__).resolve().parent
data = {k:synthetic(k) for k in ("isolated","corroborated","missing","disagreement")}
template = (HERE/"demo-template.html").read_text()
(HERE/"demo.html").write_text(template.replace("<!--REPORTS-->",json.dumps(data).replace("<","\\u003c")))
