"""The error every row reader raises for a response it can't read into rows."""


class InvalidRowError(ValueError):
    """A response, or an entry in it, doesn't have the shape or types CTA documents."""
