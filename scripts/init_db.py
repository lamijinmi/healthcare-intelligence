"""Create (or upgrade with new tables) the local database.

python -m scripts.init_db
"""

from __future__ import annotations

import logging

from app.config import get_settings
from app.logging_setup import configure_logging
from data.db import TABLES, init_db, make_engine

log = logging.getLogger("scripts.init_db")


def main() -> None:
    configure_logging()
    settings = get_settings()
    engine = make_engine(settings.storage.database_url)
    init_db(engine)
    for directory in (settings.storage.raw_dir, settings.storage.clean_dir, settings.storage.reference_dir):
        directory.mkdir(parents=True, exist_ok=True)
    log.info("Database ready at %s with %d tables: %s", engine.url, len(TABLES), ", ".join(sorted(TABLES)))


if __name__ == "__main__":
    main()
