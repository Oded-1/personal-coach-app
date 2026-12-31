"""The scripts that put the beta next to the real app must leave the real app alone."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
BETA = ROOT / "deploy" / "beta"


def tunnel(config):
    return subprocess.run(["python3", BETA / "tunnel.py", "beta.example.com", "team", "b" * 64], input=config, capture_output=True, text=True)


def test_the_tunnel_keeps_the_real_app_as_it_is():
    real = (ROOT / "deploy" / "cloudflared.yml").read_text().replace("__HOST__", "real.example.com").replace("__AUD__", "a" * 64)
    once = tunnel(real).stdout
    beta = re.search(r"  - hostname: beta.*?(?=  - service: http_status)", once, re.S).group(0)
    assert once.replace(beta, "") == real
    assert "8001" in beta and "required: true" in beta and "b" * 64 in beta
    assert once.rstrip().endswith("nothing here")                 # the catch-all stays last
    assert tunnel(once).stdout == once                            # twice changes nothing
    assert tunnel(real.replace("a" * 64, "b" * 64)).returncode != 0        # the real app's own login
    assert tunnel("something: else").returncode != 0


def test_every_beta_service_that_runs_our_code_is_walled_in():
    for f in BETA.glob("*.service"):
        text = f.read_text()
        assert "ProtectHome=true" in text and "ProtectSystem=strict" in text
        if "app/.venv" in text:
            assert "User=coachbeta" in text and "IPAddressDeny=169.254.169.254" in text


def test_scripts_parse():
    for f in [ROOT / "deploy" / "beta.sh", *BETA.glob("*.sh")]:
        assert subprocess.run(["bash", "-n", f]).returncode == 0
