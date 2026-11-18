"""Named PresidioDetector setups. app.py picks one; try_mask can compare them.

To try a variation, copy a preset and edit it. Add new presets to PRESETS so
`python -m privacy_layer.try_mask --preset NAME` can find them.
"""

from __future__ import annotations

from dataclasses import replace

from privacy_layer.adapters.presidio_detector import GlinerConfig, PresidioConfig

# DATE_TIME is left out (too noisy: "yesterday", "9am"); UK_NHS too, since it
# also matches US phone numbers.
DEFAULT = PresidioConfig(
    entities=(
        "PERSON",
        "LOCATION",
        "ORGANIZATION",
        "NRP",
        "EMAIL_ADDRESS",
        "PHONE_NUMBER",
        "URL",
        "IP_ADDRESS",
        "CREDIT_CARD",
        "IBAN_CODE",
        "US_SSN",
        "US_PASSPORT",
        "US_DRIVER_LICENSE",
        "US_BANK_NUMBER",
        "US_ITIN",
        "USERNAME",
    ),
    threshold=0.5,
    # Phone numbers score 0.4 without context words like "phone". Passport and
    # bank numbers score 0.4 only with a context word ("passport", "account")
    # and about 0.05 without, so 0.4 masks them only when the text says so.
    thresholds={"PHONE_NUMBER": 0.4, "US_PASSPORT": 0.4, "US_BANK_NUMBER": 0.4},
)

# Mask more, at the cost of false positives.
HIGH_RECALL = replace(
    DEFAULT,
    entities=(*DEFAULT.entities, "DATE_TIME"),
    threshold=0.3,
    thresholds={},
)

# Same entities on the small spaCy model, for comparing NER quality.
# Needs: python -m spacy download en_core_web_sm
SPACY_SMALL = replace(DEFAULT, spacy_model="en_core_web_sm")

# Transformer spaCy model (RoBERTa). Same labels as lg, so the mapping is unchanged.
# Needs: python -m spacy download en_core_web_trf
TRF = replace(DEFAULT, spacy_model="en_core_web_trf")

# GLiNER zero-shot PII model in place of spaCy NER; pattern recognizers unchanged.
# Needs: pip install -e '.[gliner]'; downloads the model (~200-330MB) on first start.
# Label wording follows the model card where it lists one ("name", "location city");
# organization and the NRP labels are zero-shot. Only NER types are mapped: email,
# phone, card numbers and the like stay with the pattern recognizers.
# "first name"/"last name" are left out: they split a full name into two
# placeholders, which breaks the vault's name-part lookup. GLiNER scores
# aren't on spaCy's flat 0.85 scale, so 0.4 is a starting point for the PUPA eval.
GLINER = replace(
    DEFAULT,
    gliner=GlinerConfig(
        model="knowledgator/gliner-pii-base-v1.0",
        labels={
            "name": "PERSON",
            "organization": "ORGANIZATION",
            "company": "ORGANIZATION",
            "location address": "LOCATION",
            "location street": "LOCATION",
            "location city": "LOCATION",
            "location state": "LOCATION",
            "location country": "LOCATION",
            "location zip": "LOCATION",
            "nationality": "NRP",
            "religion": "NRP",
            "political group": "NRP",
        },
        threshold=0.4,
    ),
)

# GLINER at the model card's recommended threshold, 0.3. Both cut-offs move: GLiNER's own,
# and Presidio's for the GLiNER-found types (otherwise the inherited 0.5 still applies).
# Pattern recognizers keep DEFAULT's thresholds.
GLINER_LOW = replace(
    GLINER,
    thresholds={**DEFAULT.thresholds, "PERSON": 0.3, "LOCATION": 0.3, "ORGANIZATION": 0.3, "NRP": 0.3},
    gliner=replace(GLINER.gliner, threshold=0.3) if GLINER.gliner else None,
)

PRESETS = {
    "default": DEFAULT,
    "high_recall": HIGH_RECALL,
    "spacy_small": SPACY_SMALL,
    "trf": TRF,
    "gliner": GLINER,
    "gliner_low": GLINER_LOW,
}
