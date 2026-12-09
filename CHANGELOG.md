Changes in 1.0.5
================

Improvements
------------

Security is improved by the addition of the following HTTP response headers:
* `Content-Security-Policy`
* `Cross-Origin-Embedder-Policy`
* `Cross-Origin-Opener-Policy`
* `Cross-Origin-Resource-Policy`
* `Integrity-Policy`
* `Referrer-Policy`
* `X-Content-Type-Options`

Bug fixes
---------

The `Cache-Control` HTTP header was previously missing from most responses. It
is now present in all responses with sensible values based on the specific URL.

Changes in 1.0.4
================

Bug fixes
---------

The `Vary` HTTP header was previously missing in a few places where it should
have been present. `Vary: accept` is now sent when serving static assets or any
dynamic content that negotiates the response MIME type.

URLs accepting `POST` requests now check the `Sec-Fetch-Site` header and
require it to have the value `same-origin`. This prevents other sites from
performing cross-origin `POST` requests to perform media control actions.

Changes in 1.0.3
================

Bug fixes
---------

The command URLs for controlling a player previously allowed any HTTP method.
They now correctly only allow `POST` requests, returning 405 Method Not Allowed
for any other.

All HTTP responses may, and HTTP 405 Method Not Allowed responses *must*,
contain an `Allow` header indicating what HTTP methods are permitted to the
given URL. This was previously not sent. It now is.

All URLs that support the `GET` method should also support the `HEAD` method.
They previously did not, returning 405 Method Not Allowed instead. They now do.
Also, URLs that do not support `GET` now no longer send a body in their 405
Method Not Allowed responses if the method is `HEAD`.

All URLs should support the `OPTIONS` method. They previously did not,
returning 405 Method Not Allowed instead. They now do.

The page visibility API is now used to close the SSE connection when the page
is not visible and automatically reopen it when it becomes visible again. This
prevents errors on browsers which forcefully close the SSE connection when the
page is hidden, as well as saving resources due to not keeping the connection
open when it is not needed.

Changes in 1.0.2
================

Bug fixes
---------

The package no longer depends on `aioscgi`. It should work with any ASGI
container, and should not depend on one specific one.

Changes in 1.0.1
================

Bug fixes
---------

Tests no longer depend on `pytest-asyncio`. That plugin was never used and
should not have been declared as a dependency.
