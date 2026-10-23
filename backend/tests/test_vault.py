from __future__ import annotations

from privacy_layer.core.vault import Vault


def test_case_and_whitespace_variants_share_a_placeholder() -> None:
    vault = Vault()

    assert vault.placeholder_for("Alice", "PERSON") == "[PERSON_1]"
    assert vault.placeholder_for("alice", "PERSON") == "[PERSON_1]"
    assert vault.placeholder_for("ALICE", "PERSON") == "[PERSON_1]"
    assert vault.original_for("[PERSON_1]") == "Alice"


def test_first_name_after_full_name_reuses_its_placeholder() -> None:
    vault = Vault()
    vault.placeholder_for("Maya Chen", "PERSON")

    assert vault.placeholder_for("Maya", "PERSON") == "[PERSON_1]"
    assert vault.placeholder_for("Chen", "PERSON") == "[PERSON_1]"
    assert vault.original_for("[PERSON_1]") == "Maya Chen"


def test_full_name_after_first_name_joins_and_restores_to_the_full_name() -> None:
    vault = Vault()
    vault.placeholder_for("Maya", "PERSON")

    assert vault.placeholder_for("Maya Chen", "PERSON") == "[PERSON_1]"
    assert vault.original_for("[PERSON_1]") == "Maya Chen"


def test_people_sharing_only_a_first_name_stay_distinct() -> None:
    vault = Vault()

    assert vault.placeholder_for("Maya Chen", "PERSON") == "[PERSON_1]"
    assert vault.placeholder_for("Maya Patel", "PERSON") == "[PERSON_2]"
    assert vault.placeholder_for("Patel", "PERSON") == "[PERSON_2]"


def test_honorifics_are_not_aliases() -> None:
    vault = Vault()
    vault.placeholder_for("Dr. Maya Chen", "PERSON")

    assert vault.placeholder_for("Dr. Jordan Lee", "PERSON") == "[PERSON_2]"
    assert "dr" not in vault.aliases()


def test_same_string_under_two_types_shares_a_placeholder() -> None:
    vault = Vault()

    assert vault.placeholder_for("Jordan", "PERSON") == "[PERSON_1]"
    assert vault.placeholder_for("Jordan", "LOCATION") == "[PERSON_1]"


def test_name_parts_only_alias_people() -> None:
    vault = Vault()
    vault.placeholder_for("New York", "LOCATION")

    assert vault.placeholder_for("York", "LOCATION") == "[LOCATION_2]"


def test_entity_counts_count_entities_not_spellings() -> None:
    vault = Vault()
    for original in ("Maya Chen", "Maya", "maya", "Chen"):
        vault.placeholder_for(original, "PERSON")
    vault.placeholder_for("Boston", "LOCATION")

    assert vault.entity_counts() == {"PERSON": 1, "LOCATION": 1}
