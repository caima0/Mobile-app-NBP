from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.dependencies import get_current_user, get_operation_service
from app.core.exceptions import OperationResultNotFoundError
from app.schemas.auth import UserResponse
from app.schemas.operation import OperationResultResponse
from app.services.operations import OperationService


router = APIRouter(prefix="/operations", tags=["Operations"])


@router.get(
    "/{operation_id}",
    response_model=OperationResultResponse,
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "No committed result is visible for this user and ID"},
    },
)
def read_operation_result(
    operation_id: UUID,
    response: Response,
    user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[OperationService, Depends(get_operation_service)],
) -> OperationResultResponse:
    try:
        result = service.get_result(user.id, operation_id)
    except OperationResultNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "OPERATION_RESULT_NOT_FOUND",
                "message": "No committed result is available for this operation.",
            },
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result
