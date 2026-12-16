from uuid import UUID

from app.core.exceptions import OperationResultNotFoundError
from app.db.unit_of_work import UnitOfWork
from app.schemas.operation import OperationResultResponse


class OperationService:
    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._uow = unit_of_work

    def get_result(
        self,
        user_id: UUID,
        operation_id: UUID,
    ) -> OperationResultResponse:
        operation = self._uow.operations.get(user_id, operation_id)

        if operation is None:
            # Absence is not proof of failure: the original request may still run.
            raise OperationResultNotFoundError()

        return OperationResultResponse.model_validate(operation)
