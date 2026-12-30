from __future__ import annotations

import hashlib
import http.client
import json
import re
import ssl
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode, urlsplit

if TYPE_CHECKING:
    from collections.abc import Mapping

CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
)


def tls_context(env: Mapping[str, str] | None = None) -> ssl.SSLContext:
    defaults = ssl.get_default_verify_paths()
    cafile = env.get("SSL_CERT_FILE") if env is not None else defaults.cafile
    capath = env.get("SSL_CERT_DIR") if env is not None else defaults.capath
    if not cafile and (env is None or not capath):
        cafile = next((p for p in CA_BUNDLES if Path(p).is_file()), None)
    return ssl.create_default_context(cafile=cafile, capath=capath)


_ACCEPT = (
    "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
)


def _get(url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        message = "registry requires a public HTTPS endpoint"
        raise OSError(message)
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=20, context=tls_context())
    try:
        connection.request("GET", parsed.path + ("?" + parsed.query if parsed.query else ""), headers=headers)
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    except http.client.HTTPException as error:
        raise OSError(str(error)) from error
    finally:
        connection.close()


def resolve(image: str) -> str:
    first, _, rest = image.partition("/")
    explicit = bool(rest) and ("." in first or ":" in first or first == "localhost")
    host, name = (first, rest) if explicit else ("registry-1.docker.io", image)
    if host == "docker.io":
        host = "registry-1.docker.io"
    if host == "registry-1.docker.io" and "/" not in name:
        name = "library/" + name
    name, _, tag = name.rpartition(":") if ":" in name else (name, "", "latest")
    url = f"https://{host}/v2/{name}/manifests/{tag}"
    headers = {"Accept": _ACCEPT}
    status, metadata, body = _get(url, headers)
    if status == HTTPStatus.UNAUTHORIZED:
        headers["Authorization"] = "Bearer " + _anonymous_token(metadata.get("www-authenticate", ""))
        status, metadata, body = _get(url, headers)
    if status != HTTPStatus.OK:
        message = f"registry returned HTTP {status}; no credentials were read"
        raise OSError(message)
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    if metadata.get("docker-content-digest", digest) != digest:
        message = "registry manifest digest does not match its contents"
        raise OSError(message)
    return digest


def _anonymous_token(header: str) -> str:
    challenge = dict(re.findall(r'(\w+)="([^\"]*)"', header))
    query = urlencode({k: v for k, v in challenge.items() if k in {"scope", "service"}})
    status, _, raw = _get(challenge.get("realm", "") + "?" + query, {})
    if status != HTTPStatus.OK:
        message = f"anonymous registry authentication returned {status}"
        raise OSError(message)
    token = json.loads(raw)
    return str(token.get("token", token.get("access_token", "")))
