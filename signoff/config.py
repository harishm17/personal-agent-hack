"""Keys and settings. Never print or log a value from here."""
import os
import pathlib

from dotenv import dotenv_values

ROOT = pathlib.Path(__file__).resolve().parent.parent
KEYS_FILE = pathlib.Path.home() / ".config" / "tokensand.env"

# What the shell or the host set before this process read any file. These names are never changed from a file.
_FROM_SHELL = frozenset(os.environ)


def _from_files() -> dict:
    """An optional keys file in the home folder (one file for several checkouts), then this checkout's .env, which wins over it.
    A name left empty in either file is not set there."""
    values: dict = {}
    for path in (KEYS_FILE, ROOT / ".env"):
        values.update({name: value for name, value in dotenv_values(path).items() if value})
    return {name: value for name, value in values.items() if name not in _FROM_SHELL}


os.environ.update(_from_files())


def env(name: str, default: str | None = None) -> str | None:
    """Reads the files again on a miss, so a key added mid-day needs no restart."""
    value = os.environ.get(name)
    if not value:
        value = _from_files().get(name)
        if value:
            os.environ[name] = value
    return value or default


def have(name: str) -> bool:
    return bool(env(name))


def public_url() -> str:
    """The app's public https address, no trailing slash. Empty when there is none."""
    return (env("PUBLIC_URL") or "").rstrip("/")


def mode() -> str:
    return env("SIGNOFF_MODE", "live")
