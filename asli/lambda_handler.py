"""AWS Lambda entry point for the same engine, invocable locally with SAM CLI.

The event is the one asli.local.handler already takes, so `sam local invoke`
runs exactly the code the CLI and the judge screen run. Nothing here opens a
socket unless the event sets live to true, and no AWS SDK or credential is
imported.
"""
from .local import handler as check


def handler(event, context=None):
    return check(event)
