"""Small coding-task fixture: contains one deliberate bug."""


def mean(values):
    """Return the arithmetic mean; reject empty input with ValueError."""
    if not values:
        raise ValueError("values must not be empty")
    return sum(values) / len(values)
