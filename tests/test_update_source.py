"""Project update defaults and explicit overrides, without the network or real settings."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
PROBE = '''
import json
from pathlib import Path
from unittest.mock import patch
exists = Path.exists
with patch.object(Path, "exists", lambda p: False if p.name == ".env" else exists(p)):
    from studio import config, updates
print(json.dumps({"repo": updates.REPO, "branch": updates.BRANCH, "repo_url": config.REPO_URL}))
'''
fails = []


def check(name, got, want):
    ok = got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f": {got!r}"))
    if not ok:
        fails.append(name)


with tempfile.TemporaryDirectory(prefix="pc-update-source-") as data:
    def probe(**overrides):
        env = {**os.environ, "PEAKCUT_DATA": data, "DATABASE_URL": "", "PYTHONUTF8": "1"}
        for key in ("PEAKCUT_UPDATE_REPO", "PEAKCUT_UPDATE_BRANCH", "PEAKCUT_REPO_URL"):
            env.pop(key, None)
        env.update(overrides)
        result = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env,
                                capture_output=True, text=True, encoding="utf-8", check=True, timeout=30)
        return json.loads(result.stdout)

    defaults = probe()
    check("updates default to PeakCutPro", defaults["repo"], "tarun5004/PeakCutPro")
    check("updates default to main", defaults["branch"], "main")
    check("the dashboard links to PeakCutPro", defaults["repo_url"], "https://github.com/tarun5004/PeakCutPro")
    custom = probe(PEAKCUT_UPDATE_REPO="example/custom", PEAKCUT_UPDATE_BRANCH="release",
                   PEAKCUT_REPO_URL="https://github.com/example/custom")
    check("an explicit update repository is preserved", custom["repo"], "example/custom")
    check("an explicit update branch is preserved", custom["branch"], "release")
    check("an explicit dashboard repository link is preserved", custom["repo_url"], "https://github.com/example/custom")

print("ALL PASSED" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
