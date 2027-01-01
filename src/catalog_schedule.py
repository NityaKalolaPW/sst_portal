"""Daily PW catalog scheduling uses the Indian calendar day."""
from datetime import timedelta, timezone


IST = timezone(timedelta(hours=5, minutes=30))


def refreshed_today(store, now):
    local_now = now.astimezone(IST)
    midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return store.daily_refresh_complete(midnight, midnight + timedelta(days=1))
