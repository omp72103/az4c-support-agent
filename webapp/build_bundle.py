"""Pack the agent's Python files into public/py-bundle.json, for hosts with no Python server.
index.html then runs them in the browser with Pyodide (same code, same rules, no model).

    python -m webapp.build_bundle
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["support/__init__.py", "support/agent.py", "support/parsing.py", "support/policy.py", "support/replies.py",
         "support/model_intent.py", "support/tools.py", "webapp/__init__.py", "webapp/service.py", "data/generate.py"]

if __name__ == "__main__":
    bundle = {name: (ROOT / name).read_text(encoding="utf-8") for name in FILES}
    out = ROOT / "public" / "py-bundle.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB, {len(FILES)} files)")
