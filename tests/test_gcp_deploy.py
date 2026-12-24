from __future__ import annotations

import os
import shutil
import subprocess
import unittest


class TestGcpOneClickDeployment(unittest.TestCase):
    DEPLOY_FILES = (
        os.path.join("deploy", "gcp", "deploy.sh"),
        os.path.join("deploy", "gcp", "vm-startup.sh"),
        os.path.join("deploy", "gcp", "update.sh"),
        os.path.join("deploy", "gcp", "tutorial.md"),
    )

    def test_gcp_deploy_files_exist_and_readme_links_cloud_shell_tutorial(self):
        for rel_path in self.DEPLOY_FILES:
            self.assertTrue(os.path.exists(rel_path), f"Missing {rel_path}")
            self.assertGreater(os.path.getsize(rel_path), 0, f"Empty {rel_path}")

        with open("README.md", "r", encoding="utf-8") as f:
            readme = f.read()
        self.assertIn("shell.cloud.google.com/cloudshell/editor", readme)
        self.assertIn("cloudshell_tutorial=deploy/gcp/tutorial.md", readme)

    def test_deploy_scripts_use_always_free_defaults_secret_manager_and_restricted_firewall(self):
        with open(os.path.join("deploy", "gcp", "deploy.sh"), "r", encoding="utf-8") as f:
            deploy_sh = f.read()
        self.assertIn('--machine-type="e2-micro"', deploy_sh)
        self.assertIn('--boot-disk-size="30GB"', deploy_sh)
        self.assertIn('--boot-disk-type="pd-standard"', deploy_sh)
        self.assertIn("roles/secretmanager.secretAccessor", deploy_sh)
        # Firewall rule must require explicit --source-ranges instead of opening 0.0.0.0/0 silently
        self.assertIn('--source-ranges="$DASHBOARD_SOURCE_RANGES"', deploy_sh)
        # Non-secret config passed via metadata file (immune to ',' or '@' delimiter splitting)
        self.assertIn("app-config=${TMP_META_CFG}", deploy_sh)
        self.assertNotIn("^@^", deploy_sh)
        # Stopped VM SSH failure and final IP lookup failure must not abort script prematurely
        self.assertIn("if ! gcloud compute ssh", deploy_sh)
        self.assertIn("natIP)' 2>/dev/null || true", deploy_sh)
        # Raw tokens must never be passed via VM metadata
        self.assertNotIn("DISCORD_BOT_TOKEN=", deploy_sh)
        self.assertNotIn("discord-token=${DISCORD_BOT_TOKEN}", deploy_sh)

        with open(os.path.join("deploy", "gcp", "vm-startup.sh"), "r", encoding="utf-8") as f:
            startup_sh = f.read()
        self.assertIn("gcloud secrets versions access latest", startup_sh)
        self.assertIn("chmod 600", startup_sh)
        self.assertIn("docker compose up -d --build", startup_sh)
        # git installed independently of Docker; Docker + compose plugin + daemon repaired independently
        self.assertIn("if ! command -v git", startup_sh)
        self.assertIn("! docker compose version", startup_sh)
        self.assertIn("systemctl is-active --quiet docker", startup_sh)
        # Metadata errors distinguished from 404; configured secret read errors not swallowed
        self.assertIn('http_code" == "404"', startup_sh)
        self.assertIn("get_secret_strict", startup_sh)

    def test_bash_scripts_pass_syntax_check(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available on host")
        for script in (
            os.path.join("deploy", "gcp", "deploy.sh"),
            os.path.join("deploy", "gcp", "vm-startup.sh"),
            os.path.join("deploy", "gcp", "update.sh"),
        ):
            res = subprocess.run([bash, "-n", script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"bash -n failed for {script}: {res.stderr}")

    def test_vm_startup_get_meta_distinguishes_404_from_transport_error(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available on host")

        # Extract get_meta and test with a mocked curl returning 404 vs curl exit 7 (transport failure)
        probe = r'''
set -euo pipefail
source <(sed -n '/^get_meta()/,/^}/p' deploy/gcp/vm-startup.sh)
META_URL="http://127.0.0.1"

curl() {
  local out_file=""
  while [[ $# -gt 0 ]]; do
    if [[ "$1" == "-o" ]]; then out_file="$2"; shift 2; else shift; fi
  done
  if [[ "$MOCK_MODE" == "200" ]]; then
    printf 'Team @ Night, Inc.' > "$out_file"
    printf '200'
    return 0
  elif [[ "$MOCK_MODE" == "404" ]]; then
    printf '404'
    return 0
  elif [[ "$MOCK_MODE" == "500" ]]; then
    printf '500'
    return 0
  else
    return 7
  fi
}

MOCK_MODE=200 val200="$(get_meta app-config default)"
[[ "$val200" == "Team @ Night, Inc." ]]

MOCK_MODE=404 val404="$(get_meta app-config fallback_val)"
[[ "$val404" == "fallback_val" ]]

if MOCK_MODE=500 get_meta app-config fallback_val >/dev/null 2>&1; then
  echo "ERROR: HTTP 500 should fail" >&2
  exit 1
fi

if MOCK_MODE=err get_meta app-config fallback_val >/dev/null 2>&1; then
  echo "ERROR: curl error should fail" >&2
  exit 1
fi
'''
        res = subprocess.run([bash, "-c", probe], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"get_meta behavior check failed: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
