import pytest

from ticket_pinger.signing import sign_ping, verify_ping


def test_sign_ping_is_deterministic_for_same_secret():
    assert sign_ping("ping-1", "secret") == sign_ping("ping-1", "secret")


def test_sign_ping_differs_per_ping_id():
    assert sign_ping("ping-1", "secret") != sign_ping("ping-2", "secret")


def test_sign_ping_differs_per_secret():
    assert sign_ping("ping-1", "secret-a") != sign_ping("ping-1", "secret-b")


def test_sign_ping_rejects_empty_secret():
    with pytest.raises(ValueError):
        sign_ping("ping-1", "")


def test_verify_ping_accepts_matching_token():
    token = sign_ping("ping-1", "secret")
    assert verify_ping("ping-1", token, "secret") is True


def test_verify_ping_rejects_wrong_ping_id():
    token = sign_ping("ping-1", "secret")
    assert verify_ping("ping-2", token, "secret") is False


def test_verify_ping_rejects_wrong_secret():
    token = sign_ping("ping-1", "secret")
    assert verify_ping("ping-1", token, "wrong-secret") is False


def test_verify_ping_rejects_missing_token_or_secret():
    assert verify_ping("ping-1", "", "secret") is False
    assert verify_ping("ping-1", "sometoken", "") is False
