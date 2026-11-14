"""Lettering edge cases."""
from app import lettering


def test_empty_balloon_does_not_crash():
    # A balloon whose words were all deleted in the editor once divided by zero and broke the page.
    f = lettering.face()
    assert lettering.balanced("", f, 20, 300) == [""]
    assert lettering.balanced("   ", f, 20, 300, boxed=True) == [""]
    assert lettering.balanced("HE WAS RIGHT.", f, 20, 300)
