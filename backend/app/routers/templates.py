"""Device template library endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from ..dependencies import Container, get_container
from ..schemas import TEMPLATE_ID_PATTERN, TemplateDetail, TemplateSummary

router = APIRouter(tags=["templates"])


@router.get("/templates", response_model=list[TemplateSummary], summary="List device templates")
def list_templates(container: Container = Depends(get_container)) -> list[TemplateSummary]:
    return container.templates.list()


@router.get("/templates/{template_id}", response_model=TemplateDetail, summary="Template definition and card")
def get_template(
    template_id: Annotated[str, Path(pattern=TEMPLATE_ID_PATTERN)], container: Container = Depends(get_container)
) -> TemplateDetail:
    return container.templates.get(template_id)
