"""Interactive sign-in is separate from unattended reads."""

import logging
import os
from pathlib import Path

HOME = Path.home() / ".local" / "share" / "amazon-orders-mcp"


def private_dir():
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid():
        raise PermissionError("Invalid data directory")
    HOME.chmod(0o700)
    return HOME


def session():
    from amazonorders.conf import AmazonOrdersConfig
    from amazonorders.session import AmazonSession

    class LocalConfig(AmazonOrdersConfig):
        @classmethod
        def read_environment(cls):
            return {}

    logging.getLogger("amazonauth").disabled = True
    logging.getLogger("amazonorders").disabled = True
    config = LocalConfig(
        config_path=os.devnull,
        data={
            "cookie_jar_path": str(private_dir() / "session.json"),
            "request_timeout": 25,
            "browser": "chromium",
            "domain": "amazon.com",
        },
    )
    return AmazonSession(config=config)


def authenticate():
    from amazonauth.contrib.browser.playwright import PlaywrightBrowserLogin

    account = session()
    PlaywrightBrowserLogin(account).login(timeout=1200)
    if not account.check_session():
        raise RuntimeError("Sign-in incomplete")
    (HOME / "session.json").chmod(0o600)
    (HOME / "paused").unlink(missing_ok=True)
