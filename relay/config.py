import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("relay")


@dataclass(frozen=True)
class ApnsConfig:
    key_id: str
    team_id: str
    bundle_id: str
    key_path: Path


def apns_config_from_env(env: Mapping[str, str] = os.environ) -> ApnsConfig | None:
    """None, with a warning, if anything needed to talk to APNs is missing."""
    values = {
        "APNS_KEY_ID": env.get("APNS_KEY_ID", ""),
        "APNS_TEAM_ID": env.get("APNS_TEAM_ID", ""),
        "APNS_BUNDLE_ID": env.get("APNS_BUNDLE_ID", ""),
    }
    key_path = Path(env.get("APNS_KEY_PATH", "/private_key.p8"))

    missing = [name for name, value in values.items() if not value]
    if not key_path.is_file():
        missing.append(f"key file {key_path}")
    if missing:
        logger.warning(f"APNs isn't configured (missing {', '.join(missing)}): /notify will answer 503")
        return None

    return ApnsConfig(values["APNS_KEY_ID"], values["APNS_TEAM_ID"], values["APNS_BUNDLE_ID"], key_path)
