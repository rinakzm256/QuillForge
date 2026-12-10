"""Canonical contract identity, cloning, deduplication, and exclusion-set helpers."""

from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

__all__ = [
    "JobIdentity",
    "job_identity",
    "clone_job",
    "deduplicate_jobs",
    "build_exclusion_sets",
    "is_job_excluded",
]

#: Canonical identity tuple: ``(normalized_id, normalized_publisher, normalized_topic)``.
JobIdentity = Tuple[str, str, str]


def job_identity(job: Dict[str, Any]) -> JobIdentity:
    """Computes a normalized 3-tuple identity key for duplicate comparison."""
    job_id = str(job.get("id", "")).strip().lower()
    publisher = str(job.get("publisher", "")).strip().lower()
    topic = str(job.get("topic", job.get("title", ""))).strip().lower()
    return (job_id, publisher, topic)


def clone_job(job: Dict[str, Any]) -> Dict[str, Any]:
    """Returns a deep copy of a contract dictionary so mutations remain isolated."""
    return copy.deepcopy(job)


def deduplicate_jobs(jobs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Filters an iterable of contract dictionaries to preserve only unique entries."""
    seen_ids: Set[str] = set()
    seen_signatures: Set[Tuple[str, str]] = set()
    unique: List[Dict[str, Any]] = []

    for job in jobs:
        if not isinstance(job, dict):
            continue
        job_id, publisher, topic = job_identity(job)
        sig = (publisher, topic)
        if (job_id and job_id in seen_ids) or (topic and sig in seen_signatures):
            continue
        if job_id:
            seen_ids.add(job_id)
        if topic:
            seen_signatures.add(sig)
        unique.append(clone_job(job))

    return unique


def build_exclusion_sets(
    jobs: Iterable[Dict[str, Any]],
) -> Tuple[Set[str], Set[Tuple[str, str]], Set[str]]:
    """Builds lookup sets of IDs, ``(publisher, topic)`` signatures, and topics."""
    excluded_ids: Set[str] = set()
    excluded_sigs: Set[Tuple[str, str]] = set()
    excluded_topics: Set[str] = set()

    for job in jobs:
        if not isinstance(job, dict):
            continue
        job_id, publisher, topic = job_identity(job)
        if job_id:
            excluded_ids.add(job_id)
        if topic:
            excluded_sigs.add((publisher, topic))
            excluded_topics.add(topic)

    return excluded_ids, excluded_sigs, excluded_topics


def is_job_excluded(
    candidate: Dict[str, Any],
    excluded_ids: Set[str],
    excluded_signatures: Set[Tuple[str, str]],
    excluded_topics: Optional[Set[str]] = None,
) -> bool:
    """Returns True if ``candidate`` matches an excluded ID, signature, or topic."""
    job_id, publisher, topic = job_identity(candidate)
    if job_id and job_id in excluded_ids:
        return True
    if topic and (publisher, topic) in excluded_signatures:
        return True
    if excluded_topics and topic and topic in excluded_topics:
        return True
    return False