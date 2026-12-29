"""Command-line ingestion.

Examples (from the project root, venv active):
    python -m scripts.ingest                  # all sources
    python -m scripts.ingest --groups cdc     # CDC only
    python -m scripts.ingest --datasets cms_hospital_general cdc_cdi_state
"""

from __future__ import annotations

import argparse
import logging
import sys

from app.config import get_settings
from app.logging_setup import configure_logging
from data.db import get_engine
from services.http import ApiClient
from services.pipeline import GROUPS, IngestionPipeline

log = logging.getLogger("scripts.ingest")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest public healthcare datasets into the local database.")
    parser.add_argument("--groups", nargs="*", choices=GROUPS, help="Source groups to refresh (default: all)")
    parser.add_argument("--datasets", nargs="*", help="Specific dataset keys to refresh")
    args = parser.parse_args(argv)

    configure_logging()
    settings = get_settings()
    engine = get_engine(settings.storage.database_url)
    with ApiClient(settings.http) as client:
        pipeline = IngestionPipeline(settings, engine, client, progress=lambda m: log.info(m))
        if args.datasets:
            unknown = [d for d in args.datasets if d not in pipeline.specs]
            if unknown:
                parser.error(f"Unknown dataset keys: {unknown}. Known: {sorted(pipeline.specs)}")
            results = [
                pipeline.run_dataset(d) if d != "ctgov_studies" else pipeline.run_seed_searches()[0]
                for d in args.datasets
            ]
        else:
            results = pipeline.run_groups(args.groups or list(GROUPS))

    failed = [r for r in results if r.status != "success"]
    for r in results:
        line = (
            f"[{r.status.upper():7}] {r.dataset_key:32} fetched={r.records_fetched:>8,} loaded={r.records_loaded:>8,}"
        )
        log.info(line if r.status == "success" else f"{line}  {r.message}")
        for issue in r.issues:
            log.info("            - %s", issue)
    log.info("%d succeeded, %d failed", len(results) - len(failed), len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
