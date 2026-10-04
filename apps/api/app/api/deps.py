from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.container import Container


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


def get_owner_id(container: Annotated[Container, Depends(get_container)]) -> str:
    """Single-user today. This is the seam where authentication will resolve the user."""
    return container.owner_id


ContainerDep = Annotated[Container, Depends(get_container)]
OwnerDep = Annotated[str, Depends(get_owner_id)]
