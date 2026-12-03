"""Concept upload endpoints — port of `app/routers/concepts.py`. Owner-only."""
from __future__ import annotations

import io

from django.conf import settings
from django.http import FileResponse
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import NotFound, ParseError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ..permissions import IsOwner
from ..services import concept_upload as svc


@api_view(["GET"])
@permission_classes([IsOwner])
def concepts_template(request):
    path = svc.template_path()
    if not path or not path.is_file():
        raise NotFound("Template file not found on server")
    return FileResponse(
        open(path, "rb"),
        as_attachment=True,
        filename="Concept Mapping Upload Template.xlsx",
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


@api_view(["POST"])
@permission_classes([IsOwner])
@parser_classes([MultiPartParser])
def concepts_upload(request):
    file = request.FILES.get("file")
    if not file:
        raise ParseError("No file uploaded under the 'file' field")
    if not file.name or not file.name.lower().endswith(".xlsx"):
        raise ParseError("Please upload an .xlsx workbook")
    if file.size > 10 * 1024 * 1024:
        return Response(
            {"detail": "File exceeds 10 MB"},
            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    cfg = settings.CIM_SETTINGS
    try:
        result = svc.process_upload(
            workbook=io.BytesIO(file.read()),
            keywordtools_api_key=cfg["keywordtools_api_key"],
        )
    except svc.WorkbookError as exc:
        raise ParseError(str(exc)) from exc

    return Response(result)
