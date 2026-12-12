"""Download openFDA bulk archives from the official host, and nothing else."""
from __future__ import annotations

import shutil
import ssl
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HOST = "download.open.fda.gov"
DATASETS = ("recall", "enforcement", "classification")
MAX_BYTES = 600_000_000
MACOS_CA = Path("/etc/ssl/cert.pem")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"refusing redirect to {newurl}")


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != HOST:
        raise ValueError(f"refusing to download from {url}")
    return url


def archive_name(dataset: str) -> str:
    return f"device-{dataset}-0001-of-0001.json.zip"


def tls_context() -> ssl.SSLContext:
    """Verified TLS. python.org builds on macOS ship no CA store, so use the system one."""
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and MACOS_CA.exists():
        context.load_verify_locations(MACOS_CA)
    return context


def download(raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=tls_context()))
    for dataset in DATASETS:
        name = archive_name(dataset)
        url = check_url(f"https://{HOST}/device/{dataset}/{name}")
        partial = raw_dir / f"{name}.part"
        with opener.open(url, timeout=60) as response, partial.open("wb") as out:
            size = int(response.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_BYTES:
                raise ValueError(f"{name}: unexpected size {size}")
            shutil.copyfileobj(response, out, 1 << 20)
        if partial.stat().st_size != size:
            raise ValueError(f"{name}: incomplete download")
        partial.replace(raw_dir / name)
