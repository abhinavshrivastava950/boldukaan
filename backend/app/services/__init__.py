"""Shop-scoped records shared by voice, REST and feature modules."""


class InvalidRecord(ValueError):
    """The supplied record would violate a shop rule."""


class MissingRecord(LookupError):
    """The record does not exist in this shop."""
