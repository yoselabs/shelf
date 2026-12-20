"""One root for everything this package refuses or cannot do: ``except DevError`` catches it all."""


class DevError(Exception):
    """Base of every error any_dev raises on purpose."""
