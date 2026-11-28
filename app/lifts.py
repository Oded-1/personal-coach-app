


def estimate_1rm(weight_kg: float, reps: int) -> float | None:
    """
    Estimate the one-rep max (1RM) using the Epley formula.

    Args:
        weight_kg (float): The weight lifted in kilograms.
        reps (int): The number of repetitions performed.

    Returns:
        float | None: The estimated 1RM in kilograms, or None if inputs are invalid.
    """
    if weight_kg <= 0 or reps <= 0 or reps > 12:
        return None

    if reps == 1:
        return weight_kg

    # ADJUSTED for lower estimations Epley formula: 1RM = weight * (1 + reps / 35)
    estimated_1rm = weight_kg * (1 + reps / 35)
    return estimated_1rm