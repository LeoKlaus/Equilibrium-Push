import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, exists
from sqlmodel import Session, col, select

from relay import limits
from relay.models import Activity, Device, Hub, utcnow

logger = logging.getLogger("relay")

CLEANUP_INTERVAL_SECONDS = 3600


@dataclass(frozen=True)
class CleanupResult:
    activities: int
    devices: int
    hubs: int


def run_cleanup(engine: Engine, now: datetime | None = None) -> CleanupResult:
    now = now or utcnow()
    with Session(engine) as session:
        activities = session.exec(select(Activity).where(col(Activity.updated_at) < now - limits.ACTIVITY_MAX_AGE)).all()
        for activity in activities:
            session.delete(activity)

        devices = session.exec(select(Device).where(col(Device.updated_at) < now - limits.DEVICE_MAX_AGE)).all()
        for device in devices:
            session.delete(device)
        session.flush()

        hubs = session.exec(
            select(Hub).where(
                col(Hub.touched_at) < now - limits.HUB_MAX_IDLE,
                ~exists().where(col(Device.hub_key_hash) == col(Hub.key_hash)),
            )
        ).all()
        for hub in hubs:
            session.delete(hub)
        session.commit()
    return CleanupResult(len(activities), len(devices), len(hubs))


async def cleanup_loop(engine: Engine) -> None:
    while True:
        try:
            result = run_cleanup(engine)
            if result.activities or result.devices or result.hubs:
                logger.info(
                    f"Cleaned up {result.activities} activities, {result.devices} devices and {result.hubs} hubs"
                )
        except Exception:
            logger.exception("Cleanup failed")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
