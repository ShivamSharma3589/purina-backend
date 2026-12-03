"""Exception handler."""
from __future__ import annotations

import logging
import traceback

from django.db import DatabaseError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_default

log = logging.getLogger("cim")


def exception_handler(exc, context):
    response = drf_default(exc, context)
    if response is not None:
        return response

    if isinstance(exc, DatabaseError):
        log.error("Database error: %s\n%s", exc, traceback.format_exc())
        return Response(
            {
                "detail": "Internal database error"
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    log.error("Unhandled exception: %s\n%s", exc, traceback.format_exc())
    return Response(
        {
            "detail": "Internal server error"
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
