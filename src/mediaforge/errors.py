"""Errors whose message is meant for the person using the tool."""


class MediaError(Exception):
    """Something the person can understand and act on."""


class Cancelled(Exception):
    """The work was stopped on request. Nothing was written."""
