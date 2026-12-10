"""Publisher and prompt JSON loading, genre/tier normalization, and contract pairing."""

from __future__ import annotations

import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional

__all__ = [
    "normalize_tier",
    "canonical_genre",
    "resolve_data_path",
    "load_publishers",
    "match_publishers_for_genre",
    "build_contract_entry",
    "load_raw_contracts",
]

_TIER_NAME_TO_INT: Dict[str, int] = {
    "easy": 1,
    "tier 1": 1,
    "t1": 1,
    "medium": 2,
    "tier 2": 2,
    "t2": 2,
    "hard": 3,
    "tier 3": 3,
    "t3": 3,
    "elite": 4,
    "tier 4": 4,
    "t4": 4,
}

_GENRE_ALIASES: Dict[str, str] = {
    "romance": "romance",
    "mystery": "mystery/thriller",
    "mystery/thriller": "mystery/thriller",
    "thriller": "mystery/thriller",
    "sci-fi": "science fiction",
    "scifi": "science fiction",
    "science fiction": "science fiction",
    "fantasy": "fantasy",
    "horror": "horror",
    "historical": "historical fiction",
    "historical fiction": "historical fiction",
    "action": "action/adventure",
    "action/adventure": "action/adventure",
    "adventure": "action/adventure",
    "ya": "young adult",
    "young adult": "young adult",
    "comedy": "comedy/humor",
    "comedy/humor": "comedy/humor",
    "humor": "comedy/humor",
    "literary": "literary fiction",
    "literary fiction": "literary fiction",
}

_FALLBACK_CONTRACTS: List[Dict[str, Any]] = [
    {
        "id": "job_1",
        "publisher": "Hearthside Heartbreaks",
        "tier": 1,
        "genre": "Romance",
        "subgenre": "Contemporary",
        "words": 300,
        "pay": 50,
        "topic": "Two rival bakers share a single kitchen during the town festival.",
        "keywords": ["bakery", "festival"],
    },
    {
        "id": "job_2",
        "publisher": "Pulp Planet Digest",
        "tier": 1,
        "genre": "Science Fiction",
        "subgenre": "Space Opera",
        "words": 300,
        "pay": 50,
        "topic": "A salvage crew discovers an unmapped beacon at the edge of the sector.",
        "keywords": ["beacon", "ship"],
    },
]


def resolve_data_path(filename: str) -> str:
    """Locates ``data/<filename>`` in PyInstaller's bundle or relative to the project root."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled_path = os.path.join(meipass, "data", filename)
        if os.path.exists(bundled_path):
            return bundled_path

    here = os.path.abspath(__file__)
    for levels_up in (3, 2, 4, 5):
        candidate = here
        for _ in range(levels_up):
            candidate = os.path.dirname(candidate)
        target_path = os.path.join(candidate, "data", filename)
        if os.path.exists(target_path):
            return target_path

    base_dir = meipass or os.path.dirname(os.path.dirname(os.path.dirname(here)))
    return os.path.join(base_dir, "data", filename)


def normalize_tier(raw_tier: Any) -> int:
    """Normalizes numeric or labeled publisher difficulty tiers into ``1..4``."""
    if isinstance(raw_tier, int):
        return max(1, min(4, raw_tier))
    text = str(raw_tier or "").strip().lower()
    if text.isdigit():
        return max(1, min(4, int(text)))
    return _TIER_NAME_TO_INT.get(text, 1)


def canonical_genre(raw_genre: Any) -> str:
    """Normalizes genre labels so ``prompts.json`` and ``publishers.json`` match reliably."""
    cleaned = str(raw_genre or "").strip().lower()
    if cleaned in _GENRE_ALIASES:
        return _GENRE_ALIASES[cleaned]
    primary = cleaned.split("/")[0].strip()
    return _GENRE_ALIASES.get(primary, cleaned)


def load_publishers(publishers_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Loads and normalizes publisher records from ``data/publishers.json``."""
    path = publishers_path or resolve_data_path("publishers.json")
    loaded: List[Dict[str, Any]] = []

    if not os.path.exists(path):
        return loaded

    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        pub_list = data.get("publishers", data) if isinstance(data, dict) else data
        if isinstance(pub_list, list):
            for idx, pub in enumerate(pub_list):
                if not isinstance(pub, dict):
                    continue
                name = str(pub.get("name", "")).strip()
                if not name:
                    continue
                specialties = pub.get("specialties", [])
                if isinstance(specialties, str):
                    specialties = [specialties]
                loaded.append(
                    {
                        "id": str(pub.get("id", f"pub_{idx + 1:02d}")),
                        "name": name,
                        "tier": normalize_tier(pub.get("tier", 1)),
                        "tier_label": str(pub.get("tier", "Easy")),
                        "specialties": [
                            str(s).strip() for s in specialties if str(s).strip()
                        ],
                        "pay_multiplier": float(pub.get("pay_multiplier", 1.0)),
                        "strictness": float(pub.get("strictness", 1.0)),
                        "min_words": int(pub.get("min_words", 300)),
                        "max_words": int(pub.get("max_words", 1000)),
                        "custom_note": str(pub.get("custom_note", "")).strip(),
                    }
                )
    except Exception as exc:
        print(f"[ContractLoader Warning] Could not parse publishers.json: {exc}")

    return loaded


def match_publishers_for_genre(
    publishers: List[Dict[str, Any]], genre: str
) -> List[Dict[str, Any]]:
    """Returns all publishers specializing in ``genre``, or all publishers as fallback."""
    if not publishers:
        return []

    target = canonical_genre(genre)
    matched = [
        pub
        for pub in publishers
        if any(canonical_genre(spec) == target for spec in pub.get("specialties", []))
    ]
    return matched if matched else list(publishers)


def build_contract_entry(
    raw_prompt: Dict[str, Any],
    index: int,
    publisher_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Builds a normalized contract dictionary from a prompt and optional publisher record."""
    rules = raw_prompt.get("rules", {})
    if not isinstance(rules, dict):
        rules = {}

    keywords = raw_prompt.get(
        "keywords",
        raw_prompt.get("boost_keywords", rules.get("boost_keywords", [])),
    )

    pub_name = (
        publisher_info["name"]
        if publisher_info is not None
        else str(raw_prompt.get("publisher") or "Daily Quill")
    )
    raw_tier = (
        publisher_info["tier"]
        if publisher_info is not None
        else raw_prompt.get("tier", raw_prompt.get("difficulty", rules.get("tier", 1)))
    )
    tier = normalize_tier(raw_tier)

    pay_mult = (
        float(publisher_info.get("pay_multiplier", 1.0))
        if publisher_info is not None
        else float(raw_prompt.get("pay_multiplier", 1.0))
    )
    base_pay = int(raw_prompt.get("pay", raw_prompt.get("base_pay", 50)))
    scaled_pay = (
        base_pay
        if ("pay" in raw_prompt and publisher_info is None)
        else max(10, int(round(base_pay * pay_mult)))
    )

    default_words = (
        int(publisher_info.get("min_words", 300))
        if publisher_info is not None
        else 300
    )
    words = int(
        raw_prompt.get(
            "min_words",
            raw_prompt.get(
                "words", rules.get("min_words", rules.get("words", default_words))
            ),
        )
    )

    base_id = str(raw_prompt.get("id", f"job_{index + 1}"))
    contract_id = (
        f"{base_id}_{publisher_info['id']}"
        if publisher_info is not None and publisher_info.get("id")
        else base_id
    )

    entry: Dict[str, Any] = {
        "id": contract_id,
        "prompt_id": base_id,
        "publisher": pub_name,
        "tier": tier,
        "genre": raw_prompt.get("genre", "Mystery"),
        "subgenre": raw_prompt.get("subgenre", ""),
        "title": raw_prompt.get(
            "title",
            raw_prompt.get("topic", raw_prompt.get("prompt", "The Missing Keycard")),
        ),
        "words": words,
        "pay": scaled_pay,
        "pay_multiplier": pay_mult,
        "strictness": (
            float(publisher_info.get("strictness", 1.0))
            if publisher_info is not None
            else float(raw_prompt.get("strictness", 1.0))
        ),
        "topic": raw_prompt.get(
            "topic", raw_prompt.get("prompt", "A mystery unfolds at midnight.")
        ),
        "rules": copy.deepcopy(rules),
        "keywords": list(keywords) if isinstance(keywords, list) else [],
    }

    if publisher_info is not None:
        entry["publisher_id"] = publisher_info.get("id", "")
        if publisher_info.get("custom_note"):
            entry["custom_note"] = publisher_info["custom_note"]

    max_words = raw_prompt.get(
        "max_words",
        rules.get(
            "max_words",
            publisher_info.get("max_words") if publisher_info is not None else None,
        ),
    )
    if max_words is not None:
        entry["max_words"] = max_words

    return entry


def load_raw_contracts(
    publishers: List[Dict[str, Any]],
    prompts_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Loads prompt templates from ``data/prompts.json`` and pairs them with publishers."""
    path = prompts_path or resolve_data_path("prompts.json")
    pub_by_name: Dict[str, Dict[str, Any]] = {
        pub["name"].strip().lower(): pub for pub in publishers
    }

    raw_contracts: List[Dict[str, Any]] = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            prompts_list = data.get("prompts", data) if isinstance(data, dict) else data
            for idx, prompt in enumerate(prompts_list):
                if not isinstance(prompt, dict):
                    continue

                explicit_pub = str(prompt.get("publisher", "")).strip()
                if explicit_pub:
                    matched_pub = pub_by_name.get(explicit_pub.lower())
                    raw_contracts.append(
                        build_contract_entry(prompt, idx, publisher_info=matched_pub)
                    )
                    continue

                genre_pubs = match_publishers_for_genre(
                    publishers, str(prompt.get("genre", "Mystery"))
                )
                if genre_pubs:
                    for pub_info in genre_pubs:
                        raw_contracts.append(
                            build_contract_entry(prompt, idx, publisher_info=pub_info)
                        )
                else:
                    raw_contracts.append(
                        build_contract_entry(prompt, idx, publisher_info=None)
                    )
        except Exception as exc:
            print(f"[ContractLoader Warning] Could not parse prompts.json: {exc}")

    return raw_contracts if raw_contracts else copy.deepcopy(_FALLBACK_CONTRACTS)