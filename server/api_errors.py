"""Stable, non-sensitive error envelopes for the Android-facing API."""
from typing import Any
from pydantic import BaseModel, ConfigDict


class ApiErrorInfo(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str
    message:str


class ApiErrorReply(BaseModel):
    model_config=ConfigDict(extra='forbid')
    error:ApiErrorInfo
    # Keep FastAPI's legacy detail field so existing clients remain compatible.
    detail:Any


ERROR_CODES={
    400:'invalid_request',
    401:'unauthorized',
    403:'forbidden',
    404:'not_found',
    409:'conflict',
    413:'payload_too_large',
    422:'invalid_request',
    429:'rate_limited',
    503:'service_unavailable',
    500:'internal_error',
}


def api_error_responses(*status_codes:int)->dict:
    selected=sorted(set(status_codes)|{500})
    return {status:{'model':ApiErrorReply,'description':ERROR_CODES.get(status,'request_failed')}
            for status in selected}
