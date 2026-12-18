from app.core.keys import hash_key, new_key


def test_new_key_shape_and_hash():
    key, prefix, digest = new_key()
    assert key.startswith("gw_") and key.startswith(prefix) and len(prefix) == 11
    assert digest == hash_key(key) and len(digest) == 64


def test_keys_are_unique():
    assert new_key()[0] != new_key()[0]


def test_hash_is_stable_and_differs_per_key():
    assert hash_key("a") == hash_key("a") != hash_key("b")
