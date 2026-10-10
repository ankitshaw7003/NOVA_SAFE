from dataclasses import dataclass


@dataclass
class AIEmergencyAssessment:
    """
    Represents the output of the NOVA SAFE AI emergency
    detection layer.
    """

    event_type: str
    impact_score: float
    abnormal_activity_score: float
    fire_smoke_score: float


def detect_emergency(
    *,
    impact_score: float = 0.0,
    abnormal_activity_score: float = 0.0,
    fire_smoke_score: float = 0.0,
) -> AIEmergencyAssessment:
    """
    Analyze emergency-related scores and determine
    the most likely emergency event.

    Scores must be between 0.0 and 1.0.

    This is the initial AI integration layer.
    Later, real ML/CV models can provide these scores.
    """

    # Make sure all scores stay inside the valid range.
    impact_score = max(0.0, min(1.0, impact_score))
    abnormal_activity_score = max(
        0.0,
        min(1.0, abnormal_activity_score),
    )
    fire_smoke_score = max(
        0.0,
        min(1.0, fire_smoke_score),
    )

    # Store all detection signals.
    scores = {
        "impact_score": impact_score,
        "abnormal_activity_score": abnormal_activity_score,
        "fire_smoke_score": fire_smoke_score,
    }

    # Find the strongest detection signal.
    strongest_signal = max(
        scores,
        key=scores.get,
    )

    strongest_score = scores[strongest_signal]

    # ---------------------------------------------------------
    # EVENT CLASSIFICATION
    # ---------------------------------------------------------

    if strongest_score < 0.20:

        event_type = "unknown"

    elif strongest_signal == "impact_score":

        # Very high impact → possible accident.
        if strongest_score >= 0.80:
            event_type = "accident"

        # Moderate/high impact → possible fall.
        else:
            event_type = "fall"

    elif strongest_signal == "abnormal_activity_score":

        event_type = "abnormal_activity"

    elif strongest_signal == "fire_smoke_score":

        # Very high fire/smoke confidence → fire.
        if strongest_score >= 0.80:
            event_type = "fire"

        # Lower confidence → smoke.
        else:
            event_type = "smoke"

    else:

        event_type = "unknown"

    # ---------------------------------------------------------
    # RETURN AI ASSESSMENT
    # ---------------------------------------------------------

    return AIEmergencyAssessment(
        event_type=event_type,
        impact_score=round(impact_score, 2),
        abnormal_activity_score=round(
            abnormal_activity_score,
            2,
        ),
        fire_smoke_score=round(
            fire_smoke_score,
            2,
        ),
    )
