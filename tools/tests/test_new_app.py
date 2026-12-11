"""tools/new_app.py: the license of a new app (MIT by default) lands in LICENSE, snapcraft.yaml and config.py."""

import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import new_app  # noqa: E402


class ApplyLicenseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = tmp.name
        for rel in ("LICENSE", "snap/snapcraft.yaml", "src/app/config.py"):
            os.makedirs(os.path.dirname(os.path.join(self.dest, rel)), exist_ok=True)
            shutil.copy(os.path.join(new_app.TEMPLATE, rel), os.path.join(self.dest, rel))

    def read(self, rel):
        with open(os.path.join(self.dest, rel), encoding="utf-8") as f:
            return f.read()

    def test_default_is_mit(self):
        self.assertEqual(new_app.DEFAULT_LICENSE, "MIT")
        new_app.apply_license(self.dest, "MIT", "Jane Doe", 2031)
        text = self.read("LICENSE")
        self.assertTrue(text.startswith("MIT License\n\nCopyright (c) 2031 Jane Doe\n"))
        self.assertIn("Permission is hereby granted", text)
        self.assertRegex(self.read("snap/snapcraft.yaml"), r"(?m)^license: MIT\b")
        self.assertIn('APP_LICENSE = "MIT"', self.read("src/app/config.py"))

    def test_other_license(self):
        new_app.apply_license(self.dest, "Apache-2.0", "Jane Doe", 2031)
        self.assertTrue(self.read("LICENSE").startswith("Apache-2.0\n\nCopyright (c) 2031 Jane Doe\n"))
        self.assertRegex(self.read("snap/snapcraft.yaml"), r"(?m)^license: Apache-2\.0 ")
        self.assertIn('APP_LICENSE = "Apache-2.0"', self.read("src/app/config.py"))

    def test_spdx_ids(self):
        for ok in ("MIT", "Apache-2.0", "GPL-3.0-or-later", "LicenseRef-Proprietary"):
            self.assertTrue(new_app.SPDX_ID.fullmatch(ok), ok)
        for bad in ("", "MIT License", "../x", "-MIT"):
            self.assertFalse(new_app.SPDX_ID.fullmatch(bad), bad)


class TemplateTest(unittest.TestCase):
    def test_template_license_is_mit(self):
        with open(os.path.join(new_app.TEMPLATE, "LICENSE"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("MIT License"))
        self.assertIn(new_app.T_AUTHOR, text)          # new_app replaces it with the app's author
        with open(os.path.join(new_app.TEMPLATE, "snap", "snapcraft.yaml"), encoding="utf-8") as f:
            self.assertTrue(re.search(r"(?m)^license: MIT\b", f.read()))


if __name__ == "__main__":
    unittest.main()


class NoUrlTest(unittest.TestCase):
    """An empty url is a valid choice (user's choice 2026-12-11): no App page link, a bare `url:` in the description."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = tmp.name
        for rel in ("snap/snapcraft.yaml", "www/index.html", "src/app/config.py"):
            os.makedirs(os.path.dirname(os.path.join(self.dest, rel)), exist_ok=True)
            with open(os.path.join(new_app.TEMPLATE, rel), encoding="utf-8") as f:
                text = f.read().replace(new_app.T_URL, "")       # what main() does before apply_no_url
            with open(os.path.join(self.dest, rel), "w", encoding="utf-8", newline="") as f:
                f.write(text)

    def read(self, rel):
        with open(os.path.join(self.dest, rel), encoding="utf-8") as f:
            return f.read()

    def test_template_has_the_url_everywhere(self):
        for rel in ("snap/snapcraft.yaml", "www/index.html", "src/app/config.py"):
            with open(os.path.join(new_app.TEMPLATE, rel), encoding="utf-8") as f:
                self.assertIn(new_app.T_URL, f.read(), rel)

    def test_no_app_page_link(self):
        new_app.apply_no_url(self.dest)
        html = self.read("www/index.html")
        self.assertNotIn('id="help-page"', html)
        self.assertNotIn('href=""', html)
        self.assertIn('id="btn-about"', html)           # the rest of the help menu stays

    def test_bare_url_key_in_description(self):
        new_app.apply_no_url(self.dest)
        yaml = self.read("snap/snapcraft.yaml")
        self.assertRegex(yaml, r"(?m)^  url:$")
        self.assertRegex(yaml, r"(?m)^  author: ACME Automation$")
        self.assertIn('APP_URL = ""', self.read("src/app/config.py"))


class TemplateIgnoreTest(unittest.TestCase):
    """What of the template stays out of a new app: build output, dev files, the UI kit gallery."""

    def test_gallery_stays_in_the_template(self):
        www = os.path.join(new_app.TEMPLATE, "www")
        names = ["kit.js", "kit.css", "app.js", "index.html", "kit-gallery.html", "kit-gallery.js"]
        self.assertEqual(new_app.template_ignore(www, names), {"kit-gallery.html", "kit-gallery.js"})
        for name in new_app.TEMPLATE_ONLY_WWW:
            self.assertTrue(os.path.isfile(os.path.join(www, name)), name)

    def test_gallery_names_elsewhere_are_copied(self):
        other = os.path.join(new_app.TEMPLATE, "tests")
        self.assertEqual(new_app.template_ignore(other, ["kit-gallery.html"]), set())

    def test_build_output_and_dev_files(self):
        skip = new_app.template_ignore(new_app.TEMPLATE, ["src", "prime", "parts", ".dev", ".ui-check", "x.snap", "www"])
        self.assertEqual(skip, {"prime", "parts", ".dev", ".ui-check", "x.snap"})
