import pytest

from orderline import auth


@pytest.fixture(autouse=True)
def cheap_password_hashing(monkeypatch):
    """scrypt is meant to be slow; the tests don't need that."""
    monkeypatch.setattr(auth, "SCRYPT_N", 2**10)


@pytest.fixture(autouse=True)
def no_real_warm_up(monkeypatch):
    """Apps started in tests never warm real models (that would load, or even download, speech models)."""
    from orderline import warmup

    async def instant(settings, menu, state, **kwargs):
        state.update(done=True, steps={})
        return state

    monkeypatch.setattr(warmup, "warm_up", instant)
