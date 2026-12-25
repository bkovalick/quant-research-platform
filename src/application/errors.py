"""What can go wrong in a service, in plain terms. The controller turns each into an HTTP status."""


class InvalidInput(Exception):
    """The request doesn't make sense: bad or missing values."""


class NotFound(Exception):
    """Nothing exists with that name or id."""


class Conflict(Exception):
    """The request is fine, but can't be done right now."""


class BrokerStopped(Exception):
    """The broker failed partway through a list of orders."""
