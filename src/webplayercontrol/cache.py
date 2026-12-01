"""Cache-Control header values."""

IMMUTABLE = b"max-age=31536000, immutable, stale-while-revalidate=31536000"
"""
The cache-control header value for an immutable response.

This is suitable for static assets served by hash. It indicates that the response can be
cached effectively forever and never needs reloading for any reason.
"""

NO_STORE = b"no-store"
"""
The cache-control header value for a response that must not be cached at all.

This is suitable for API responses where the only purpose of making the request is to
obtain up-to-date information so storing the data in a cache would be pointless.
"""

STATIC = b"max-age=300"
"""
The cache-control header value for a response that can be reused for a modest time.

This is suitable for static responses that do not change continuously but cannot be
IMMUTABLE because they have fixed URLs and IMMUTABLE would prevent them from being
replaced when upgrading to a newer version of WebPlayerControl.
"""

ZERO = b"max-age=0"
"""
The cache-control header value for a response that should always be revalidated.

This is suitable for asset responses at URLs that come and go. They should always be
revalidated when possible, but if it is not possible to revalidate the response (e.g.
due to a cache being disconnected from the origin), the response can be reused to
prevent the client from seeing an error.
"""
