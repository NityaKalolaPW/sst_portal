"""Remove expired SST sessions, login challenges and unused invite credentials."""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deployment.postgres_store import PostgresStore
from src.catalog_sync import validate_connection_target


def main():
    store = None
    try:
        from psycopg.conninfo import conninfo_to_dict
        dsn = os.environ['SST_CATALOG_DATABASE_URL']
        config = conninfo_to_dict(dsn)
        validate_connection_target(config.get('user',''),config.get('host',''))
        store = PostgresStore(dsn)
        print(json.dumps(store.cleanup_expired()))
    except Exception as error:
        print(json.dumps({'status':'failed','errorType':type(error).__name__}),file=sys.stderr)
        return 1
    finally:
        if store:
            store.pool.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
