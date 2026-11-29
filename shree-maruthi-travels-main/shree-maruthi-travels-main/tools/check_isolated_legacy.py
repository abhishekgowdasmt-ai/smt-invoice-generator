"""Run Flask security and inquiry checks with temporary SQLite and RAC stores."""
import argparse
import os
from pathlib import Path
import shutil
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


def main(browser=None):
    source = Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix="smt-flask-tests-") as folder:
        root = Path(folder)
        files = [*source.glob("backend/*.py"), *source.glob("frontend/templates/**/*.html")]
        if browser:
            files.extend(source.glob("frontend/static/js/*.js"))
            files.append(source / "tools/outstation_browser_flow.py")
        files.extend(source / name for name in (
            "tests/test_phase2_security.py", "start.sh", "rac/frontend/src/App.jsx",
            "rac/backend/src/server.js", "rac/backend/db/seed.js", "rac/backend/db/init-data.sh",
        ))
        for path in files:
            target = root / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        env = {key: value for key, value in os.environ.items() if key.upper() in {
            "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "LOCALAPPDATA", "USERPROFILE", "APPDATA",
        }}
        env["STAFF_EMAILS"] = "supervisor@example.invalid"
        if browser:
            env.update(STAFF_TOKEN=secrets.token_hex(32), RAC_JWT_SECRET=secrets.token_hex(32))
            subprocess.run([sys.executable, str(root / "tools/outstation_browser_flow.py"), str(browser)],
                           cwd=root, env=env, timeout=90, check=True)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=root, env=env, timeout=60, check=False,
        )
        return result.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", type=Path, help="Also run the outstation flow in headless Chrome")
    sys.exit(main(parser.parse_args().browser))
