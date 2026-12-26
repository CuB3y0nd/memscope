"""Trusted connection to the same isolated Codex App Server used for investigation."""

import os


def account_environment() -> dict[str, str]:
    """The launcher needs the account directory, immutable image and local proxy."""
    return {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "CODEX_HOME",
            "XDG_RUNTIME_DIR",
            "DOCKER_HOST",
            "WSL_DISTRO_NAME",
            "HTTPS_PROXY",
            "https_proxy",
            "MEMSCOPE_ANALYST_IMAGE",
        )
        if key in os.environ
    }
