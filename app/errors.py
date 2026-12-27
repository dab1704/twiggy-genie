"""One error format for the whole API: {"error": {"code": "...", "message": "..."}}."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

# Every error code and the HTTP status it is sent with.
STATUS = {
    "ALLERGEN_CONFLICT": 409,
    "DIET_CONFLICT": 409,
    "OVER_BUDGET": 409,
    "HIGH_VALUE_NEEDS_CONFIRMATION": 409,
    "RESTAURANT_CLOSED": 409,
    "DIFFERENT_RESTAURANT": 409,
    "NO_ADDRESS": 409,
    "OUT_OF_AREA": 409,
    "QUANTITY_INVALID": 422,
    "CONFIRMATION_INVALID": 409,
    "CONFIRMATION_EXPIRED": 409,
    "CANNOT_CANCEL": 409,
    "APPROVAL_REQUIRED": 409,  # an outside AI app must wait for the user to approve on our website
    "NOT_FOUND": 404,
    "UNAUTHORIZED": 401,
    "EMAIL_TAKEN": 409,
    "INVALID_INPUT": 422,
    "RATE_LIMITED": 429,
    "BUSY": 409,  # the chat is still answering your last message
    # Two extra codes so that even our own failures keep the same format:
    "INTERNAL_ERROR": 500,
    "UNAVAILABLE": 503,
}


class AppError(Exception):
    """Raise this anywhere in our code. The handler below turns it into the JSON error."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = STATUS[code]


def error_response(code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=STATUS[code], content={"error": {"code": code, "message": message}})


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return error_response(exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        # Only the field name and the rule are used. The value the user sent is NOT repeated,
        # because it could be a password.
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"] if part != "body")
        return error_response("INVALID_INPUT", f"{field}: {first['msg']}" if field else first["msg"])

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "INVALID_INPUT"
        message = "Not found" if exc.status_code == 404 else "Request not allowed"
        return error_response(code, message)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        # Details stay out of the response (and out of the logs we write).
        return error_response("INTERNAL_ERROR", "Something went wrong on our side")
