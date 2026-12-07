import math

import pytest

from app.ai.emergency_decision import (
    make_emergency_decision,
    determine_risk_level,
)


def test_low_confidence_accident():
    result = make_emergency_decision(
        event_type="accident",
        confidence=0.10,
        severity=0.10,
    )

    assert result.risk_score == 0.10
    assert result.risk_level == "Safe"
    assert result.emergency_action_required is False


def test_high_risk_accident():
    result = make_emergency_decision(
        event_type="accident",
        confidence=0.95,
        severity=0.95,
    )

    assert result.risk_score == 0.95
    assert result.risk_level == "Critical"
    assert result.emergency_action_required is True


def test_confirmed_fall():
    result = make_emergency_decision(
        event_type="fall",
        confidence=0.90,
        confirmed=True,
    )

    assert result.risk_score == 0.91
    assert result.risk_level == "Critical"


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_non_finite_confidence_rejected(value):
    with pytest.raises(ValueError):
        make_emergency_decision(
            event_type="accident",
            confidence=value,
        )


def test_invalid_risk_score_rejected():
    with pytest.raises(ValueError):
        determine_risk_level(float("nan"))
