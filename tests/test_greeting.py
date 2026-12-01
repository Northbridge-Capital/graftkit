import graftkit


def test_greet() -> None:
    assert graftkit.greet("Ada") == "Hello, Ada!"


def test_greet_can_shout() -> None:
    assert graftkit.greet("Ada", shout=True) == "HELLO, ADA!"
