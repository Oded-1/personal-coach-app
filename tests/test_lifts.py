"""Tests for 1RM estimate"""

from app import lifts

def test_80KG_8reps():
    result = lifts.estimate_1rm(80, 8)
    assert round(result, 1) == 98.3
    
def test_55KG_5reps():
    result = lifts.estimate_1rm(55, 5)
    assert round(result, 1) == 62.9

def test_100KG_1reps():
    result = lifts.estimate_1rm(100, 1)
    assert round(result, 1) == 100.0

def test_0KG():
    result = lifts.estimate_1rm(0, 8)
    assert result is None

def test_14reps():
    result = lifts.estimate_1rm(40, 14)
    assert result is None

def test_0reps():
    result = lifts.estimate_1rm(100, 0)
    assert result is None


