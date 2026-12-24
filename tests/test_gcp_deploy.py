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

    def test_deploy_scripts_use_always_free_defaults_and_secret_manager(self):
        with open(os.path.join("deploy", "gcp", "deploy.sh"), "r", encoding="utf-8") as f:
            deploy_sh = f.read()
        self.assertIn('--machine-type="e2-micro"', deploy_sh)
        self.assertIn('--boot-disk-size="30GB"', deploy_sh)
        self.assertIn('--boot-disk-type="pd-standard"', deploy_sh)
        self.assertIn("roles/secretmanager.secretAccessor", deploy_sh)
        # Raw tokens must never be passed via VM metadata
        self.assertNotIn("DISCORD_BOT_TOKEN=", deploy_sh)
        self.assertNotIn("discord-token=${DISCORD_BOT_TOKEN}", deploy_sh)

        with open(os.path.join("deploy", "gcp", "vm-startup.sh"), "r", encoding="utf-8") as f:
            startup_sh = f.read()
        self.assertIn("gcloud secrets versions access latest", startup_sh)
        self.assertIn("chmod 600", startup_sh)
        self.assertIn("docker compose up -d --build", startup_sh)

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


if __name__ == "__main__":
    unittest.main()
