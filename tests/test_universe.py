"""The proposed universe is internally consistent."""
from src.universe import validate_universe, companies


def test_universe_is_consistent():
    assert validate_universe() == []


def test_universe_size():
    assert 24 <= len(companies()) <= 26
    assert len(companies(pilot_only=True)) == 8
