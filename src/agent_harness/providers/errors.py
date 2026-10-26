from openai import (
    APIError, 
    APITimeoutError, 
    APIConnectionError, 
    APIResponseValidationError,
    APIStatusError
)
from agent_harness.providers.base import ModelError

def classify_api_error(error: APIError) -> ModelError:
    message = "Model request failed."
    category = "unknown"
    retryable = False
    status_code = None
    match error:
        case APITimeoutError():
            message = "Model request timed out."
            category = "timeout"
            retryable = True
        case APIConnectionError():
            message = "Could not connect to the model service."
            category = "connection_error"
            retryable = True
        case APIResponseValidationError():
            message = "Model service returned an invalid response."
            category = "invalid_response"
            status_code = error.status_code
        case APIStatusError():
            status_code = error.status_code
            match status_code:
                case 408:
                    message = "Model request timed out."
                    category = "timeout"
                    retryable = True
                case 429:
                    message = "Model request was rate limited."
                    category = "rate_limit"
                    retryable = True
                case x if 500 <= x <= 599:
                    message = "Model service encountered a server error."
                    category = "server_error"
                    retryable = True
                case 401:
                    message = "Model service authentication failed."
                    category = "authentication_error"
                case 403:
                    message = "Model service denied access."
                    category = "permission_denied"
                case x if 400 <= x <= 499:
                    message = "Model service rejected the request."
                    category = "invalid_request"
    return ModelError(
        message=message,
        category=category,
        retryable=retryable,
        status_code=status_code
    )