"""Handling of static asset files."""

import binascii
import importlib.resources
from base64 import b64encode, urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from logging import getLogger
from os import environ
from pathlib import Path
from typing import TYPE_CHECKING

from .cache import IMMUTABLE
from .utils import (
    CONTENT_SECURITY_POLICY_COMMON,
    acceptable,
    allows_method,
    discards_request,
    security_headers,
    send_error,
    unmodified,
)

if TYPE_CHECKING:
    from asgi_types import (
        ASGISendCallable,
        HTTPScope,
    )

    from .utils import HTTPApplication


@dataclass(frozen=True)
class _FileType:
    """Information about a particular file type."""

    __slots__ = {
        "mime_type": "The MIME type of files with this extension.",
        "template": "Whether this file type permits template substitutions.",
    }

    mime_type: bytes
    template: bool


_FILE_TYPES = {
    "css": _FileType(mime_type=b"text/css", template=False),
    "html": _FileType(mime_type=b"text/html", template=True),
    "js": _FileType(mime_type=b"text/javascript", template=False),
}
"""All known file types, by file extension."""


@dataclass
class _Asset:
    """Information about an individual asset."""

    __slots__ = {
        "content": "The content of the asset.",
        "etag": "The ETag header value.",
        "extracted": "The path to which the asset was extracted for pathsend.",
        "file_type": "The file type.",
    }

    content: bytes
    etag: bytes
    extracted: Path | None
    file_type: _FileType


class AssetHandler:
    """A handler that knows how to deal with static asset files."""

    __slots__ = {
        "_assets": "A mapping from hash value to _Asset object.",
        "_hashes": "A mapping from filename to hash value.",
        "_html_csp": "The Content-Security-Policy directives to use for HTML files.",
        "_warned": "Whether the missing pathsend extension warning has been shown yet.",
    }

    _assets: dict[bytes, _Asset]
    _hashes: dict[str, bytes]
    _html_csp: list[bytes]
    _warned: bool

    def __init__(self) -> None:
        """Initialize the asset handler."""
        self._warned = False

        # Load all the assets into memory.
        by_name = {
            i.name: _Asset(
                content=i.read_bytes(),
                etag=b"",
                extracted=None,
                file_type=_FILE_TYPES[i.name.rsplit(".", 1)[-1]],
            )
            for i in (importlib.resources.files(__package__) / "assets").iterdir()
        }

        # Hash the ones that are not templates, because we already know their content.
        self._hashes = {
            k: sha256(v.content).digest()
            for k, v in by_name.items()
            if not v.file_type.template
        }

        # Preprocess the ones that are templates; they can depend on any non-template
        # files, but not other templates since that could create a loop of changing hash
        # values.
        for k, v in by_name.items():
            if v.file_type.template:
                v.content = self._preprocess(k, v.content, self._hashes)

        # Add the preprocessed templates to the hash dictionary.
        self._hashes.update(
            (
                (k, sha256(v.content).digest())
                for k, v in by_name.items()
                if v.file_type.template
            ),
        )

        # Create the hash-to-asset dictionary.
        self._assets = {self._hashes[k]: v for k, v in by_name.items()}

        # Fill in the ETag header values.
        for k, v in self._assets.items():
            v.etag = b'"' + b64encode(k) + b'"'

        # If an assets directory was specified, extract them.
        if (extract_dir := environ.get("WEBPLAYERCONTROL_ASSETS")) is not None:
            extract_dir = Path(extract_dir)
            extract_dir.mkdir(parents=True, exist_ok=True)
            for k, v in self._assets.items():
                dest = extract_dir / urlsafe_b64encode(k).decode("ASCII")
                dest.write_bytes(v.content)
                v.extracted = dest

        # Create the CSP header by starting with the common header and adding extra
        # permission to load scripts, load stylesheets, open API connections. For
        # scripts, we can use hashes to identify exactly which scripts are permitted,
        # according to CSP3 specification §6.1.11. For stylesheets, even though
        # subresource integrity is permitted on <link> elements, according to CSP3
        # specification §6.1.14, hashes are *not* permitted for external stylesheets, so
        # there, we just permit “self” and rely on SRI to catch any badness.
        csp_scripts: list[bytes] = []
        for k, v in self._assets.items():
            if v.file_type.mime_type == b"text/javascript":
                csp_scripts.append(k)
        self._html_csp = [
            *CONTENT_SECURITY_POLICY_COMMON,
            b"connect-src 'self'",
            b"script-src-elem " + b" ".join(self._csp_hash(i) for i in csp_scripts),
            b"style-src-elem 'self'",
        ]

    @staticmethod
    def _preprocess(name: str, content: bytes, hashes: dict[str, bytes]) -> bytes:
        """
        Preprocess an asset file.

        Every occurrence of {{hash:<filename>}} will be replaced with the SHA256 of
        <filename>, encoded with base64. Every occurrence of {{hash-urlsafe:<filename>}}
        will be replaced with the SHA256 of <filename>, encoded with URL-safe base64.

        :param name: The name of this asset.
        :param content: The content to preprocess.
        :param hashes: The hashes of the assets.
        """
        for prefix, encode in (
            (b"{{hash:", b64encode),
            (b"{{hash-urlsafe:", urlsafe_b64encode),
        ):
            while (pos := content.find(prefix)) >= 0:
                end_pos = content.find(b"}}", pos)
                if end_pos < 0:
                    msg = f"Asset {name} contains {prefix} without matching b'}}'"
                    raise ValueError(msg)
                target_name = content[pos + len(prefix) : end_pos].decode("UTF-8")
                content = (
                    content[:pos] + encode(hashes[target_name]) + content[end_pos + 2 :]
                )
        return content

    @staticmethod
    def _csp_hash(raw_hash: bytes) -> bytes:
        """
        Convert a raw SHA-256 hash value into a quoted CSP directive.

        :param raw_hash: The raw hash value.
        :return: The CSP directive, including single quotes.
        """
        return b"'sha256-" + b64encode(raw_hash) + b"'"

    def handler_for_hash(
        self,
        path: str,
    ) -> HTTPApplication | None:
        """
        Get a handler for a request for an asset hash, if the path is one.

        :param path: The request path, excluding the application mount point and leading
            slash.
        :return: A handler that sends the asset, if an asset matches, or None of :param
            path: is not an asset hash.
        """
        try:
            h = urlsafe_b64decode(path.encode("UTF-8"))
        except binascii.Error:
            return None
        if (asset := self._assets.get(h)) is None:
            return None
        return partial(self._handle, asset=asset, cache_control=IMMUTABLE)

    def handler_for_name(
        self,
        name: str,
        cache_control: bytes,
    ) -> HTTPApplication:
        """
        Get a handler for a request for an asset by filename.

        :param name: The filename of the asset.
        :param cache_control: The value of the cache-control header to return.
        :return: A handler that sends the asset.
        :throws KeyError: If :param name: does not match any asset.
        """
        return partial(
            self._handle,
            asset=self._assets[self._hashes[name]],
            cache_control=cache_control,
        )

    @security_headers(csp=False)
    @allows_method("GET")
    @discards_request
    async def _handle(
        self,
        scope: HTTPScope,
        send: ASGISendCallable,
        *,
        asset: _Asset,
        cache_control: bytes,
    ) -> None:
        """
        Handle a request as a static asset.

        :param scope: The scope.
        :param send: The event-send function.
        :param asset: Which asset to send.
        :param cache_control: The value of the cache-control header.
        """
        # Check that the asset’s content type is acceptable to the client.
        if not acceptable(asset.file_type.mime_type, scope["headers"]):
            await send_error(send, 406, "Not Acceptable")
            return

        # Prepare the headers.
        content_type = asset.file_type.mime_type
        if content_type.startswith(b"text/"):
            content_type += b"; charset=utf-8"
        if asset.file_type.mime_type == b"text/html":
            csp = self._html_csp
        else:
            csp = CONTENT_SECURITY_POLICY_COMMON
        headers = [
            (b"content-security-policy", b"; ".join(csp)),
            (b"content-type", content_type),
            (b"content-length", str(len(asset.content)).encode("ASCII")),
            (b"cache-control", cache_control),
            (b"etag", asset.etag),
            (b"vary", b"accept"),
        ]

        # Check if the client is doing a conditional request that should be skipped.
        if unmodified(asset.etag, scope["headers"]):
            await send(
                {
                    "type": "http.response.start",
                    "status": 304,
                    "headers": headers,
                },
            )
            await send({"type": "http.response.body", "body": b""})
            return

        # Send the asset content.
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        if asset.extracted is not None:
            if "http.response.pathsend" in scope.get("extensions", {}):
                await send(
                    # asgi_types doesn’t know about pathsend
                    {  # pyright: ignore [reportArgumentType]
                        "type": "http.response.pathsend",
                        "path": str(asset.extracted),
                    },
                )
                return
            if not self._warned:
                getLogger(__name__).warning(
                    "WEBPLAYERCONTROL_ASSETS unused; server does not support "
                    "http.response.pathsend",
                )
                self._warned = True
        await send({"type": "http.response.body", "body": asset.content})
