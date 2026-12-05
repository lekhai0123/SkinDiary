"""Small, fail-closed primitives for serialized local model-device changes."""
from __future__ import annotations

import hmac
import os


class DeviceTransitionError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def authorized_control_token(candidate: str | None, expected: str | None = None) -> bool:
    expected = expected if expected is not None else os.environ.get("MODEL_CONTROL_TOKEN")
    return bool(candidate and expected and hmac.compare_digest(candidate, expected))


def transition_model(
    model,
    torch_module,
    current: str,
    target: str,
    *,
    minimum_gpu_free_mib: int = 3072,
    minimum_cpu_free_mib: int = 3072,
    minimum_gpu_reserve_after_mib: int = 512,
):
    """Move one resident module while the caller holds its inference lock.

    CUDA transfers are refused unless there is a conservative pre-allocation
    reserve, then rolled back if the transfer fails or consumes that reserve.
    The helper never downloads weights or changes model identity.
    """
    if current not in ("cpu", "cuda") or target not in ("cpu", "cuda"):
        raise DeviceTransitionError("invalid_device")
    if current == target:
        return {"device": current, "cuda_free_mib": None}

    if target == "cuda":
        if not torch_module.cuda.is_available():
            raise DeviceTransitionError("cuda_unavailable")
        try:
            free_bytes, _ = torch_module.cuda.mem_get_info()
        except Exception:
            raise DeviceTransitionError("cuda_memory_unavailable") from None
        free_mib = int(free_bytes // (1024 * 1024))
        if free_mib < minimum_gpu_free_mib:
            raise DeviceTransitionError("insufficient_gpu_headroom")
    else:
        try:
            import psutil
            free_mib = int(psutil.virtual_memory().available // (1024 * 1024))
        except Exception:
            raise DeviceTransitionError("system_memory_unavailable") from None
        if free_mib < minimum_cpu_free_mib:
            raise DeviceTransitionError("insufficient_system_memory")

    try:
        model.to(target)
        if target == "cuda":
            torch_module.cuda.synchronize()
            free_after, _ = torch_module.cuda.mem_get_info()
            free_after_mib = int(free_after // (1024 * 1024))
            if free_after_mib < minimum_gpu_reserve_after_mib:
                raise DeviceTransitionError("gpu_reserve_exhausted")
        else:
            free_after_mib = None
    except DeviceTransitionError:
        try:
            model.to(current)
            if current == "cuda":
                torch_module.cuda.synchronize()
            torch_module.cuda.empty_cache()
        except Exception:
            raise DeviceTransitionError("rollback_failed") from None
        raise
    except Exception:
        try:
            model.to(current)
            if current == "cuda":
                torch_module.cuda.synchronize()
            torch_module.cuda.empty_cache()
        except Exception:
            raise DeviceTransitionError("rollback_failed") from None
        raise DeviceTransitionError("transfer_failed") from None

    if current == "cuda":
        torch_module.cuda.empty_cache()
    return {"device": target, "cuda_free_mib": free_after_mib}
