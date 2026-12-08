"""Contract tests for the title + thumbnail copy pair."""

import pytest

from experiments.thumbnail_generator.copy_contract import (
    example_pairs,
    validate_copy,
)


@pytest.mark.parametrize(("title", "thumb"), example_pairs())
def test_positive_examples_pass(title, thumb):
    check = validate_copy(title, thumb)
    assert check.ok, check.issues


def test_thumbnail_repeating_title_is_rejected():
    check = validate_copy("Doctor to Streamer", "DOCTOR TO STREAMER")
    assert not check.ok
    assert any("repeats title" in issue for issue in check.issues)


def test_too_many_words_is_rejected():
    check = validate_copy(
        "He Left Medicine to Become a Streamer",
        "HE LEFT MEDICINE FOR STREAMING",
    )
    assert not check.ok
    assert any("<= 4 words" in issue for issue in check.issues)


def test_generic_clickbait_is_rejected():
    check = validate_copy(
        "He Left Medicine to Become a Streamer",
        "THIS IS CRAZY",
    )
    assert not check.ok
    assert any("generic words" in issue for issue in check.issues)


def test_missing_curiosity_gap_is_rejected():
    check = validate_copy(
        "He Left Medicine to Become a Streamer",
        "MEDICINE STREAMER",
    )
    assert not check.ok
    assert any("question, stake, consequence" in issue for issue in check.issues)


def test_two_questions_are_rejected():
    check = validate_copy(
        "Why Did He Leave Medicine?",
        "WAS IT WORTH IT?",
    )
    assert not check.ok
    assert any("only one" in issue for issue in check.issues)


def test_lowercase_is_rejected():
    check = validate_copy(
        "He Left Medicine to Become a Streamer",
        "why throw it away?",
    )
    assert not check.ok
    assert any("uppercase" in issue for issue in check.issues)
