"""Preflight helpers for opt-in local smoke checks."""


async def require_loaded_model(model):
    """Refuse before any indexing or inference unless the intended model is resident."""
    state_probe=getattr(model,'loaded_state',None)
    if not callable(state_probe):
        raise RuntimeError('Cannot verify LM Studio model state; no smoke inference was sent.')
    state=await state_probe()
    if state=='loaded':
        return
    if state=='not_loaded':
        raise RuntimeError('Configured LM Studio model is not loaded; no smoke inference was sent.')
    if state=='unavailable':
        raise RuntimeError('LM Studio model catalog is unavailable or unauthorized; check local API auth/connectivity. No smoke inference was sent.')
    raise RuntimeError(f'Unexpected LM Studio model state {state!r}; no smoke inference was sent.')
