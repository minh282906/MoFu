"""The secure connection to GitHub, on computers whose own list of root certificates is out of date."""

from __future__ import annotations

import ssl
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from mofu import update
from mofu.core import model_packs, net
from mofu.core.messages import in_language


class RootCertificates(unittest.TestCase):
    def setUp(self) -> None:
        net._context.cache_clear()
        self.addCleanup(net._context.cache_clear)

    def test_githubs_root_is_trusted_when_windows_does_not_have_it(self) -> None:
        with mock.patch.object(ssl.SSLContext, "load_default_certs", lambda *args: None):
            context = net._context()
        names = {dict(part[0] for part in root["subject"]).get("commonName") for root in context.get_ca_certs()
                 if ssl.cert_time_to_seconds(root["notAfter"]) > time.time()}
        self.assertLessEqual({"ISRG Root X1", "ISRG Root X2"}, names)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_a_refused_certificate_is_not_blamed_on_the_network(self) -> None:
        refused = urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate has expired"))
        with mock.patch.object(urllib.request, "urlopen", side_effect=refused):
            for ask in (lambda: model_packs.fetch_sums("https://example.invalid/"), lambda: update.check("0.1.0")):
                with self.assertRaises(net.CertificateProblem) as caught:
                    ask()
                self.assertIn("ngày giờ", in_language(caught.exception, "vi"))
                self.assertIn("date and time", in_language(caught.exception, "en"))

    def test_other_failures_stay_as_they_are(self) -> None:
        with mock.patch.object(urllib.request, "urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(urllib.error.URLError):
                update.check("0.1.0")


if __name__ == "__main__":
    unittest.main()
