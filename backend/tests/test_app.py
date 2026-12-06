"""app.py's environment handling. Importing app.py builds the pipeline, so
these tests check failures that happen before any model loads."""

from __future__ import annotations

import importlib

import pytest

# app.py imports the Presidio adapter at module level.
pytest.importorskip("presidio_analyzer")


def test_unknown_presidio_preset_fails_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIVACY_LAYER_DETECTOR", "presidio")
    monkeypatch.setenv("PRIVACY_LAYER_PRESIDIO_PRESET", "not_a_preset")

    with pytest.raises(RuntimeError, match="PRIVACY_LAYER_PRESIDIO_PRESET"):
        importlib.import_module("privacy_layer.app")


def test_unknown_decision_preset_fails_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIVACY_LAYER_DETECTOR", "decision")  # unset would let backend/.env decide
    monkeypatch.setenv("PRIVACY_LAYER_DECISION_PRESET", "not_a_preset")

    with pytest.raises(RuntimeError, match="PRIVACY_LAYER_DECISION_PRESET"):
        importlib.import_module("privacy_layer.app")


def test_decision_finder_preset_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIVACY_LAYER_DETECTOR", "decision")
    monkeypatch.setenv("PRIVACY_LAYER_DECISION_PRESET", "standard")
    monkeypatch.setenv("PRIVACY_LAYER_PRESIDIO_PRESET", "not_a_preset")

    with pytest.raises(RuntimeError, match="PRIVACY_LAYER_PRESIDIO_PRESET"):
        importlib.import_module("privacy_layer.app")
