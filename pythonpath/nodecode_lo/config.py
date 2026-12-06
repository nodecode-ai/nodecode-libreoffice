"""Local configuration storage for Nodecode Cyber v1 for LibreOffice."""

from __future__ import annotations

import json
import os
import pathlib
import stat
from dataclasses import asdict, dataclass
from typing import Mapping, Optional
from urllib.parse import urlparse

DEFAULT_BASE_URL = "https://api.nodecode.ai/v1"
DEFAULT_MODEL = "nodecode-cyber-v1"
DEFAULT_MAX_TOKENS = 1024
DEFAULT_TEMPERATURE = 0.3
DEFAULT_TIMEOUT_SECS = 60
DEFAULT_TARGET_LANGUAGE = "English"


class ConfigError(ValueError):
    """Raised when a configuration value is invalid."""


@dataclass
class NodecodeConfig:
    base_url: str = DEFAULT_BASE_URL
    api_key: str = ""
    model: str = DEFAULT_MODEL
    max_tokens: int = DEFAULT_MAX_TOKENS
    temperature: float = DEFAULT_TEMPERATURE
    timeout_secs: int = DEFAULT_TIMEOUT_SECS
    target_language: str = DEFAULT_TARGET_LANGUAGE

    def normalized(self) -> "NodecodeConfig":
        base = normalize_base_url(self.base_url)
        model = (self.model or "").strip() or DEFAULT_MODEL
        key = (self.api_key or "").strip()
        try:
            max_tokens = int(self.max_tokens)
        except (TypeError, ValueError) as exc:
            raise ConfigError("max_tokens must be an integer") from exc
        if max_tokens < 16 or max_tokens > 32768:
            raise ConfigError("max_tokens must be between 16 and 32768")

        try:
            temperature = float(self.temperature)
        except (TypeError, ValueError) as exc:
            raise ConfigError("temperature must be a number") from exc
        if temperature < 0.0 or temperature > 2.0:
            raise ConfigError("temperature must be between 0.0 and 2.0")

        try:
            timeout_secs = int(self.timeout_secs)
        except (TypeError, ValueError) as exc:
            raise ConfigError("timeout_secs must be an integer") from exc
        if timeout_secs < 5 or timeout_secs > 600:
            raise ConfigError("timeout_secs must be between 5 and 600")

        lang = (self.target_language or "").strip() or DEFAULT_TARGET_LANGUAGE
        return NodecodeConfig(
            base_url=base,
            api_key=key,
            model=model,
            max_tokens=max_tokens,
            temperature=round(temperature, 3),
            timeout_secs=timeout_secs,
            target_language=lang,
        )


def normalize_base_url(raw: str) -> str:
    value = (raw or "").strip() or DEFAULT_BASE_URL
    value = value.rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError("base_url must be a valid http:// or https:// URL")
    return value


def default_config_path(env: Optional[Mapping[str, str]] = None) -> pathlib.Path:
    env_map = os.environ if env is None else env
    override = (env_map.get("NODECODE_LO_CONFIG") or "").strip()
    if override:
        return pathlib.Path(override).expanduser()
    if os.name == "nt":
        appdata = env_map.get("APPDATA") or str(pathlib.Path.home() / "AppData" / "Roaming")
        return pathlib.Path(appdata) / "nodecode-libreoffice" / "config.json"
    xdg = env_map.get("XDG_CONFIG_HOME")
    base = pathlib.Path(xdg).expanduser() if xdg else pathlib.Path.home() / ".config"
    return base / "nodecode-libreoffice" / "config.json"


def load_config(
    path: Optional[pathlib.Path] = None,
    env: Optional[Mapping[str, str]] = None,
) -> NodecodeConfig:
    env_map = os.environ if env is None else env
    cfg_path = path or default_config_path(env_map)
    raw_data: dict = {}
    if cfg_path.exists():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_data = loaded
        except (OSError, ValueError):
            raw_data = {}

    cfg = NodecodeConfig(
        base_url=str(raw_data.get("base_url") or env_map.get("NODECODE_BASE_URL") or DEFAULT_BASE_URL),
        api_key=str(raw_data.get("api_key") or env_map.get("NODECODE_API_KEY") or ""),
        model=str(raw_data.get("model") or env_map.get("NODECODE_MODEL") or DEFAULT_MODEL),
        max_tokens=raw_data.get("max_tokens", DEFAULT_MAX_TOKENS),
        temperature=raw_data.get("temperature", DEFAULT_TEMPERATURE),
        timeout_secs=raw_data.get("timeout_secs", DEFAULT_TIMEOUT_SECS),
        target_language=str(raw_data.get("target_language") or DEFAULT_TARGET_LANGUAGE),
    )
    try:
        return cfg.normalized()
    except ConfigError:
        return NodecodeConfig(api_key=str(env_map.get("NODECODE_API_KEY") or "").strip())


def save_config(cfg: NodecodeConfig, path: Optional[pathlib.Path] = None) -> pathlib.Path:
    clean = cfg.normalized()
    cfg_path = path or default_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(cfg_path.parent, stat.S_IRWXU)
        except OSError:
            pass
    payload = json.dumps(asdict(clean), indent=2, sort_keys=True) + "\n"
    tmp_path = cfg_path.with_suffix(".json.tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    os.replace(tmp_path, cfg_path)
    return cfg_path
