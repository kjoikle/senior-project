"""Detector backed by presidio-analyzer (spaCy NER plus pattern recognizers)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider

from privacy_layer.core.types import Span

LANGUAGE = "en"


def _username_recognizer() -> PatternRecognizer:
    """USERNAME: "@handle" and Reddit-style "u/name". Presidio has no such type.

    The lookbehinds keep the "@domain" of an email address and the "u/" inside
    a URL path from matching.
    """
    return PatternRecognizer(
        supported_entity="USERNAME",
        supported_language=LANGUAGE,
        patterns=[
            Pattern("at_handle", r"(?<![\w.@])@[A-Za-z0-9_]{2,30}\b", 0.6),
            Pattern("reddit_user", r"(?<![\w/])u/[A-Za-z0-9_-]{3,20}\b", 0.6),
        ],
        context=["handle", "username", "user", "follow", "twitter", "instagram", "tiktok", "reddit", "discord"],
    )


def _nlp_configuration(spacy_model: str) -> dict[str, object]:
    """Presidio's default NLP config, except ORGANIZATION is not ignored (the
    default drops it entirely for false positives).

    model_to_presidio_entity_mapping translates spaCy's NER labels into
    Presidio entity types; labels not mapped, or listed in labels_to_ignore,
    are dropped.

    TODO: this copies Presidio's conf/default.yaml to change one line. Loading
    that file and removing ORGANIZATION from labels_to_ignore would track
    upstream defaults instead.
    """
    return {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": LANGUAGE, "model_name": spacy_model}],
        "ner_model_configuration": {
            "model_to_presidio_entity_mapping": {
                "PER": "PERSON",
                "PERSON": "PERSON",
                "NORP": "NRP",
                "FAC": "LOCATION",
                "LOC": "LOCATION",
                "GPE": "LOCATION",
                "LOCATION": "LOCATION",
                "ORG": "ORGANIZATION",
                "ORGANIZATION": "ORGANIZATION",
                "DATE": "DATE_TIME",
                "TIME": "DATE_TIME",
            },
            "labels_to_ignore": [
                "CARDINAL",
                "EVENT",
                "LANGUAGE",
                "LAW",
                "MONEY",
                "ORDINAL",
                "PERCENT",
                "PRODUCT",
                "QUANTITY",
                "WORK_OF_ART",
            ],
        },
    }


@dataclass(frozen=True)
class PresidioConfig:
    """One detector setup. Named setups live in presidio_presets.py.

    `thresholds` overrides `threshold` per entity type. `allow_list` holds
    strings never to mask.
    """

    entities: Sequence[str]
    threshold: float
    thresholds: Mapping[str, float] = field(default_factory=dict)
    allow_list: Sequence[str] = ()
    spacy_model: str = "en_core_web_lg"


class PresidioDetector:
    """Finds the configured entity types, keeping results at or above their threshold.

    Building the engine loads the spaCy model, so construct once at startup; a
    missing model or an unknown entity name fails there rather than per request.
    """

    def __init__(self, config: PresidioConfig) -> None:
        nlp_engine = NlpEngineProvider(nlp_configuration=_nlp_configuration(config.spacy_model)).create_engine()
        self._engine = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=[LANGUAGE])
        self._engine.registry.add_recognizer(_username_recognizer())

        unknown = set(config.entities) - set(self._engine.get_supported_entities(LANGUAGE))
        if unknown:
            raise ValueError(f"Unsupported entity types: {sorted(unknown)}")

        self._entities = list(config.entities)
        self._thresholds = {e: config.thresholds.get(e, config.threshold) for e in config.entities}
        self._allow_list = list(config.allow_list)

    def detect(self, text: str) -> list[Span]:
        results = self._engine.analyze(
            text=text,
            language=LANGUAGE,
            entities=self._entities,
            allow_list=self._allow_list or None,
            score_threshold=min(self._thresholds.values(), default=0.0),
        )
        return [
            Span(start=r.start, end=r.end, entity_type=r.entity_type, score=r.score)
            for r in results
            if r.score >= self._thresholds[r.entity_type]
        ]
