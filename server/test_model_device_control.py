from types import SimpleNamespace

import pytest

from model_device_control import (
    DeviceTransitionError,
    authorized_control_token,
    transition_model,
)


class FakeModel:
    def __init__(self, fail_targets=()):
        self.device = "cpu"
        self.calls = []
        self.fail_targets = set(fail_targets)

    def to(self, device):
        self.calls.append(device)
        if device in self.fail_targets:
            raise RuntimeError("synthetic transfer failure")
        self.device = device
        return self


class FakeCuda:
    def __init__(self, free_mib=(4096, 2048), available=True):
        self.free_mib = iter(free_mib)
        self.available = available
        self.calls = []

    def is_available(self):
        return self.available

    def mem_get_info(self):
        return next(self.free_mib) * 1024 * 1024, 11 * 1024**3

    def synchronize(self):
        self.calls.append("synchronize")

    def empty_cache(self):
        self.calls.append("empty_cache")


def test_control_token_requires_configured_constant_time_match():
    assert authorized_control_token("secret", "secret")
    assert not authorized_control_token("wrong", "secret")
    assert not authorized_control_token("secret", None)
    assert not authorized_control_token(None, "secret")


def test_same_device_does_not_move_or_query_cuda():
    model = FakeModel()
    torch = SimpleNamespace(cuda=FakeCuda())
    result = transition_model(model, torch, "cpu", "cpu")
    assert result == {"device": "cpu", "cuda_free_mib": None}
    assert model.calls == []


def test_gpu_move_requires_headroom_and_preserves_cpu_model_on_rejection():
    model = FakeModel()
    torch = SimpleNamespace(cuda=FakeCuda((2048,)))
    with pytest.raises(DeviceTransitionError) as exc:
        transition_model(model, torch, "cpu", "cuda", minimum_gpu_free_mib=3072)
    assert exc.value.code == "insufficient_gpu_headroom"
    assert model.device == "cpu" and model.calls == []


def test_gpu_move_rolls_back_when_post_move_reserve_is_too_low():
    model = FakeModel()
    torch = SimpleNamespace(cuda=FakeCuda((4096, 256)))
    with pytest.raises(DeviceTransitionError) as exc:
        transition_model(model, torch, "cpu", "cuda", minimum_gpu_free_mib=3072)
    assert exc.value.code == "gpu_reserve_exhausted"
    assert model.device == "cpu" and model.calls == ["cuda", "cpu"]
    assert "empty_cache" in torch.cuda.calls


def test_failed_transfer_rolls_back_without_leaking_exception_text():
    model = FakeModel(fail_targets={"cuda"})
    torch = SimpleNamespace(cuda=FakeCuda((4096,)))
    with pytest.raises(DeviceTransitionError) as exc:
        transition_model(model, torch, "cpu", "cuda", minimum_gpu_free_mib=3072)
    assert exc.value.code == "transfer_failed"
    assert "synthetic" not in str(exc.value)
    assert model.device == "cpu" and model.calls == ["cuda", "cpu"]


def test_cuda_move_refuses_when_cuda_is_unavailable():
    model = FakeModel()
    torch = SimpleNamespace(cuda=FakeCuda(available=False))
    with pytest.raises(DeviceTransitionError) as exc:
        transition_model(model, torch, "cpu", "cuda")
    assert exc.value.code == "cuda_unavailable"
    assert model.calls == []
