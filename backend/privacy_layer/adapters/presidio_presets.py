"""Named PresidioDetector setups. app.py picks one; try_mask can compare them.

To try a variation, copy a preset and edit it. Add new presets to PRESETS so
`python -m privacy_layer.try_mask --preset NAME` can find them.
"""

from __future__ import annotations

from dataclasses import replace

from privacy_layer.adapters.presidio_detector import PresidioConfig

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

PRESETS = {
    "default": DEFAULT,
    "high_recall": HIGH_RECALL,
    "spacy_small": SPACY_SMALL,
}
