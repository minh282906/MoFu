"""HTTPS for the two things MoFu fetches: its models and its own updates.

Python on Windows trusts only the root certificates already stored on the computer. Windows adds new roots when its
own programs need them, so on some computers GitHub's root is missing, or only an expired copy of it is there, while
the browser opens the same page. The Mozilla list shipped with MoFu is therefore trusted as well."""

from __future__ import annotations

import functools
import ssl
import urllib.error
import urllib.request

import certifi


class CertificateProblem(OSError):
    """The secure connection was refused. Trying again does not help; the date or a filtering program may be why."""

    def __init__(self, reason: BaseException) -> None:
        vi = (f"Máy này không xác nhận được chứng chỉ bảo mật của trang tải ({reason}). Hãy kiểm tra ngày giờ của "
              "Windows, và phần mềm diệt virus hoặc proxy nếu có, rồi thử lại.")
        en = (f"This computer could not verify the download site's security certificate ({reason}). Check the date "
              "and time in Windows, and any antivirus or proxy, then try again.")
        super().__init__(vi)
        self.texts = {"vi": vi, "en": en}


@functools.lru_cache(maxsize=1)
def _context() -> ssl.SSLContext:
    context = ssl.create_default_context()               # what Windows trusts, a company's own roots included
    context.load_verify_locations(certifi.where())
    return context


def open_url(request: urllib.request.Request, timeout: float):
    try:
        return urllib.request.urlopen(request, timeout=timeout, context=_context())
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise CertificateProblem(exc.reason) from exc
        raise
