import pytest

from orderline import auth


@pytest.fixture(autouse=True)
def cheap_password_hashing(monkeypatch):
    """scrypt is meant to be slow; the tests don't need that."""
    monkeypatch.setattr(auth, "SCRYPT_N", 2**10)
