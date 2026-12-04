"""The served recipe contract's evidence label for a family registered by data (miner-ux 8682 J2; release 9318: a new
family's door start refused ``served recipe scope is unregistered``).

Claims:
1. The five named scopes keep their labels, byte for byte.
2. A data family's own public development scope (the form `data_family_build` checks its facts against) reads as
   public physical development material, as F08's and F02's do.
3. Any other scope still refuses, typed.

Every value is a SYNTHETIC fixture.
"""

from __future__ import annotations

import pytest

from carbon.reconstruction import served_recipe_contract as served


def _contract(scope):
    return served.ServedRecipeContract(
        "synthetic-family",
        "1.0",
        {"id": "synthetic-family", "version": "1.0"},
        "sha256:" + "0" * 64,
        scope,
    )


@pytest.mark.parametrize(
    "scope,label",
    [
        ("PUBLIC_SYNTHETIC_DEVELOPMENT_ONLY", "DEVELOPMENT_PUBLIC_SYNTHETIC"),
        ("PUBLIC_BATTERY_DEVELOPMENT_ONLY", "DEVELOPMENT_PUBLIC_BATTERY"),
        ("PUBLIC_PHYSICAL_DEVELOPMENT_ONLY", "DEVELOPMENT_PUBLIC_PHYSICAL"),
        ("PUBLIC_F08_DEVELOPMENT_ONLY", "DEVELOPMENT_PUBLIC_PHYSICAL"),
        ("PUBLIC_F02_DEVELOPMENT_ONLY", "DEVELOPMENT_PUBLIC_PHYSICAL"),
    ],
)
def test_the_named_scopes_keep_their_labels(scope, label):
    assert _contract(scope).evidence_label == label


@pytest.mark.parametrize(
    "scope",
    [
        "PUBLIC_DATA_FAMILY_DEVELOPMENT_ONLY",
        "PUBLIC_EXAMPLE_FAMILY_DEVELOPMENT_ONLY",
        "PUBLIC_X1_DEVELOPMENT_ONLY",
    ],
)
def test_a_data_familys_own_scope_is_public_physical_development(scope):
    assert _contract(scope).evidence_label == "DEVELOPMENT_PUBLIC_PHYSICAL"


@pytest.mark.parametrize(
    "scope",
    [
        "PUBLIC_DEVELOPMENT_ONLY",
        "public_x_development_only",
        "PUBLIC_X_DEVELOPMENT_ONLY ",
        "HIDDEN_X_DEVELOPMENT_ONLY",
        "PUBLIC_X-Y_DEVELOPMENT_ONLY",
        "PUBLIC_X_OFFICIAL",
        "",
        None,
    ],
)
def test_any_other_scope_still_refuses(scope):
    with pytest.raises(ValueError, match="served recipe scope is unregistered"):
        _ = _contract(scope).evidence_label


def test_the_family_form_is_the_data_family_builds_own():
    assert served._FAMILY_SCOPE.pattern == r"PUBLIC_[A-Z0-9_]+_DEVELOPMENT_ONLY"
