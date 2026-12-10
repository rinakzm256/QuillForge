"""Client contract catalog loading, deduplication, pool, and active queue management."""

from domain.contracts.catalog_loader import (
    build_contract_entry,
    canonical_genre,
    load_publishers,
    load_raw_contracts,
    match_publishers_for_genre,
    normalize_tier,
)
from domain.contracts.contract_pool import ContractPool
from domain.contracts.contract_queue import AutosaveTriggered, ContractQueue
from domain.contracts.deduplication import (
    JobIdentity,
    build_exclusion_sets,
    clone_job,
    deduplicate_jobs,
    is_job_excluded,
    job_identity,
)

__all__ = [
    "JobIdentity",
    "ContractPool",
    "AutosaveTriggered",
    "ContractQueue",
    "normalize_tier",
    "canonical_genre",
    "load_publishers",
    "match_publishers_for_genre",
    "build_contract_entry",
    "load_raw_contracts",
    "job_identity",
    "clone_job",
    "deduplicate_jobs",
    "build_exclusion_sets",
    "is_job_excluded",
]