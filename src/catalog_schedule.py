"""Daily PW catalog scheduling uses the Indian calendar day."""
from datetime import time, timedelta, timezone


IST = timezone(timedelta(hours=5, minutes=30))
EARLIEST_START = time(2, 15)
LATEST_START = time(7)


def scheduled_refresh(store, now):
    local_now = now.astimezone(IST)
    midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    if store.daily_refresh_complete(midnight, midnight + timedelta(days=1)):
        return 'already_fresh'
    if not EARLIEST_START <= local_now.time() < LATEST_START:
        return 'outside_window'
    return 'ready'
