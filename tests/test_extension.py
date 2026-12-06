"""Unit, package integrity, live API, and LibreOffice unopkg tests."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pythonpath"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_oxt
from nodecode_lo.client import NodecodeClient, NodecodeClientError, strip_reasoning_tags
from nodecode_lo.config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    ConfigError,
    NodecodeConfig,
    load_config,
    normalize_base_url,
    save_config,
)
from nodecode_lo.prompts import (
    PromptError,
    build_continue_messages,
    build_edit_messages,
    build_summarize_messages,
    build_translate_messages,
)


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class ConfigTests(unittest.TestCase):
    def test_save_and_load_roundtrip_and_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = pathlib.Path(td) / "nodecode" / "config.json"
            cfg = NodecodeConfig(
                base_url="https://api.nodecode.ai/v1/",
                api_key="nc_test_key_123",
                model="nodecode-cyber-v1",
                max_tokens=512,
                temperature=0.2,
                timeout_secs=45,
            )
            save_config(cfg, cfg_path)
            loaded = load_config(cfg_path, env={})
            self.assertEqual(loaded.base_url, DEFAULT_BASE_URL)
            self.assertEqual(loaded.api_key, "nc_test_key_123")
            self.assertEqual(loaded.max_tokens, 512)
            self.assertEqual(loaded.temperature, 0.2)
            self.assertEqual(loaded.timeout_secs, 45)
            if os.name != "nt":
                mode = stat.S_IMODE(cfg_path.stat().st_mode)
                self.assertEqual(mode, 0o600)

    def test_env_fallback_when_file_missing(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = pathlib.Path(td) / "missing.json"
            loaded = load_config(
                cfg_path,
                env={
                    "NODECODE_API_KEY": "env_secret",
                    "NODECODE_BASE_URL": "https://api.nodecode.ai/v1/",
                    "NODECODE_MODEL": "nodecode-decide-v1",
                },
            )
            self.assertEqual(loaded.api_key, "env_secret")
            self.assertEqual(loaded.base_url, DEFAULT_BASE_URL)
            self.assertEqual(loaded.model, "nodecode-decide-v1")

    def test_validation_rejects_bad_values(self):
        with self.assertRaises(ConfigError):
            normalize_base_url("ftp://api.nodecode.ai/v1")
        with self.assertRaises(ConfigError):
            NodecodeConfig(max_tokens=4).normalized()
        with self.assertRaises(ConfigError):
            NodecodeConfig(temperature=3.5).normalized()
        with self.assertRaises(ConfigError):
            NodecodeConfig(timeout_secs=1).normalized()


class PromptTests(unittest.TestCase):
    def test_all_prompt_builders(self):
        self.assertEqual(len(build_continue_messages("Hello world")), 2)
        self.assertIn("concise", build_edit_messages("Draft text", "make concise")[1]["content"])
        self.assertIn("Summarize", build_summarize_messages("Long paragraph")[1]["content"])
        self.assertIn("Dutch", build_translate_messages("Hello", "Dutch")[1]["content"])

    def test_empty_inputs_raise(self):
        with self.assertRaises(PromptError):
            build_continue_messages("   ")
        with self.assertRaises(PromptError):
            build_edit_messages("Text", "")
        with self.assertRaises(PromptError):
            build_translate_messages("Text", "  ")


class ClientTests(unittest.TestCase):
    def test_chat_completion_and_think_strip(self):
        captured = {}

        def fake_open(req, timeout=None):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            payload = {
                "choices": [
                    {
                        "message": {
                            "content": "<think>internal reasoning</think>Clean output paragraph."
                        }
                    }
                ]
            }
            return _FakeResponse(json.dumps(payload).encode("utf-8"))

        client = NodecodeClient(NodecodeConfig(api_key="nc_abc"), opener=fake_open)
        out = client.chat_completion(build_continue_messages("Start"))
        self.assertEqual(out, "Clean output paragraph.")
        self.assertEqual(captured["url"], "https://api.nodecode.ai/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer nc_abc")
        self.assertEqual(captured["body"]["model"], DEFAULT_MODEL)
        self.assertFalse(captured["body"]["stream"])

    def test_missing_key_raises(self):
        client = NodecodeClient(NodecodeConfig(api_key=""))
        with self.assertRaises(NodecodeClientError):
            client.chat_completion(build_continue_messages("Hello"))

    def test_http_401_error(self):
        def fake_open(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url,
                401,
                "Unauthorized",
                {},
                io.BytesIO(b'{"error":{"message":"Invalid key"}}'),
            )

        client = NodecodeClient(NodecodeConfig(api_key="bad"), opener=fake_open)
        with self.assertRaises(NodecodeClientError) as ctx:
            client.chat_completion(build_continue_messages("Hello"))
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn("401", str(ctx.exception))

    def test_list_models_and_test_connection(self):
        def fake_open(req, timeout=None):
            return _FakeResponse(
                json.dumps(
                    {"data": [{"id": "nodecode-cyber-v1"}, {"id": "nodecode-decide-v1"}]}
                ).encode("utf-8")
            )

        client = NodecodeClient(NodecodeConfig(), opener=fake_open)
        ok, msg = client.test_connection()
        self.assertTrue(ok)
        self.assertIn("nodecode-cyber-v1", msg)
        self.assertEqual(strip_reasoning_tags("<think>x</think>hi"), "hi")


class PackageAndIntegrationTests(unittest.TestCase):
    def test_build_oxt_and_validate_contents(self):
        with tempfile.TemporaryDirectory() as td:
            oxt_path = pathlib.Path(td) / "nodecode-test.oxt"
            build_oxt.build_oxt(oxt_path)
            self.assertTrue(oxt_path.is_file())
            with zipfile.ZipFile(oxt_path, "r") as zf:
                names = set(zf.namelist())
                for req in build_oxt.PACKAGE_FILES:
                    self.assertIn(req, names)
                desc = ET.fromstring(zf.read("description.xml"))
                desc_text = zf.read("description.xml").decode("utf-8")
                self.assertIn("ai.nodecode.libreoffice", desc_text)
                self.assertIn("https://nodecode.ai/cyber", desc_text)
                self.assertNotIn("\u2014", desc_text)
                self.assertIsNotNone(desc)

    @unittest.skipUnless(importlib.util.find_spec("uno") is not None, "LibreOffice python-uno not installed")
    def test_uno_addon_registration(self):
        sys.path.insert(0, str(ROOT))
        import nodecode_addon

        self.assertEqual(nodecode_addon.IMPL_NAME, "ai.nodecode.libreoffice.ProtocolHandler")
        helper = nodecode_addon.g_ImplementationHelper
        self.assertTrue(helper.supportsService(nodecode_addon.IMPL_NAME, "com.sun.star.frame.ProtocolHandler"))
        self.assertIn(
            "com.sun.star.frame.ProtocolHandler",
            helper.getSupportedServiceNames(nodecode_addon.IMPL_NAME),
        )

    @unittest.skipUnless(shutil.which("unopkg") is not None, "LibreOffice unopkg not installed")
    def test_unopkg_install_list_remove_e2e(self):
        with tempfile.TemporaryDirectory() as td:
            oxt_path = pathlib.Path(td) / "nodecode-cyber-v1-0.1.0.oxt"
            profile_dir = pathlib.Path(td) / "lo-profile"
            build_oxt.build_oxt(oxt_path)
            env_flag = f"-env:UserInstallation=file://{profile_dir}"
            add = subprocess.run(
                ["unopkg", "add", "--suppress-license", env_flag, str(oxt_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(add.returncode, 0, msg=f"unopkg add failed: {add.stdout} {add.stderr}")
            lst = subprocess.run(
                ["unopkg", "list", env_flag],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(lst.returncode, 0, msg=f"unopkg list failed: {lst.stdout} {lst.stderr}")
            self.assertIn("ai.nodecode.libreoffice", lst.stdout)
            self.assertIn("is registered: yes", lst.stdout)
            self.assertIn("nodecode_addon.py", lst.stdout)
            self.assertIn("ProtocolHandler.xcu", lst.stdout)
            self.assertIn("Addons.xcu", lst.stdout)
            rem = subprocess.run(
                ["unopkg", "remove", env_flag, "ai.nodecode.libreoffice"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(rem.returncode, 0, msg=f"unopkg remove failed: {rem.stdout} {rem.stderr}")

    @unittest.skipUnless(os.environ.get("RUN_LIVE_API_TEST") == "1", "Set RUN_LIVE_API_TEST=1 for live endpoint check")
    def test_live_nodecode_models_endpoint(self):
        client = NodecodeClient(NodecodeConfig())
        models = client.list_models()
        self.assertIn("nodecode-cyber-v1", models)


if __name__ == "__main__":
    unittest.main()
