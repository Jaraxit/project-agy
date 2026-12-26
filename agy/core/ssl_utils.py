"""Shared SSL context helper using certifi CA bundle when available.

Avoids Windows certificate store expiration failures (``CERTIFICATE_VERIFY_FAILED``)
across urllib, torch.hub, and HuggingFace downloads.
"""

from __future__ import annotations

import os
import ssl


def certifi_cafile() -> str | None:
    """Return ``certifi.where()`` path if certifi is installed and file exists."""
    try:
        import certifi

        ca = certifi.where()
        if ca and os.path.isfile(ca):
            return ca
    except Exception:
        pass
    return None


def get_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext backed by certifi's CA bundle (or system default fallback)."""
    ca = certifi_cafile()
    if ca:
        return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


def apply_certifi_env() -> str | None:
    """Set SSL_CERT_FILE / REQUESTS_CA_BUNDLE for libraries like torch.hub & huggingface_hub."""
    ca = certifi_cafile()
    if ca:
        os.environ.setdefault("SSL_CERT_FILE", ca)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)
    return ca
