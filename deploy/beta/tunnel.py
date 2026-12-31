"""Add the beta to cloudflared's config: old config in, new config out.
    python3 tunnel.py HOST TEAM AUD < config.yml > new.yml
Everything that's there stays exactly as it is; only the beta's own part is added or replaced."""

import re
import sys


def add(config: str, host: str, team: str, aud: str) -> str:
    part = (f"  - hostname: {host}\n    service: http://127.0.0.1:8001\n    originRequest:\n      access:\n"
            f"        required: true          # no Cloudflare login for THIS app = no way in\n"
            f"        teamName: {team}\n        audTag:\n          - {aud}\n")
    config = re.sub(rf"(?m)^  - hostname: {re.escape(host)}\n(?:    .*\n)*", "", config)
    if aud in config:
        raise SystemExit("That AUD tag belongs to the real app. The beta needs its own login (Access application).")
    last = re.search(r"(?m)^  - service: http_status:404", config)
    if not last:
        raise SystemExit("The tunnel's config doesn't look as expected, so nothing was changed.")
    return config[:last.start()] + part + config[last.start():]


if __name__ == "__main__":
    sys.stdout.write(add(sys.stdin.read(), *sys.argv[1:4]))
