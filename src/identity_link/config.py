"""Configuration — env-only (per platform convention: no secrets in code)."""
import os


def database_url() -> str:
    url = os.environ.get("IDENTITY_LINK_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "IDENTITY_LINK_DATABASE_URL is not set "
            "(example: postgresql+psycopg2://<user>:<password>@<db-host>:5432/identity_link)"
        )
    return url


def token_secret() -> bytes:
    secret = os.environ.get("IDENTITY_LINK_TOKEN_SECRET")
    if not secret:
        raise RuntimeError("IDENTITY_LINK_TOKEN_SECRET is not set (env-only config)")
    return secret.encode("utf-8")


DEFAULT_ORG_ID = "org-demo-0000"
DEFAULT_SITE_ID = "site-demo-0000"
