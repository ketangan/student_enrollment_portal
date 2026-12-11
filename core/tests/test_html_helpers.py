"""testing.html: semantic element checks that ignore styling classes and markup order."""
from testing.html import elements, find, text

PAGE = b"""<main><h1 class="pt-title-1">Studio
  prep</h1>
<button class="pt-btn pt-btn--secondary" type="button" data-calendar-close>Cancel</button>
<button type="submit" data-calendar-close>Save</button>
<label class="pt-sr-only" for="loc">Location</label>
<span class="status draft">Draft</span></main>"""


def test_matches_behaviour_not_styling_or_attribute_order():
    assert find(PAGE, "button", type="button", data_calendar_close=True, text_is="Cancel")
    restyled = PAGE.replace(b'class="pt-btn pt-btn--secondary" type="button"', b'type="button" class="btn"')
    assert find(restyled, "button", type="button", data_calendar_close=True, text_is="Cancel")


def test_text_collapses_whitespace_and_requires_exact_match():
    assert [text(h1) for h1 in find(PAGE, "h1")] == ["Studio prep"]
    assert not find(PAGE, "h1", text_is="Studio")


def test_attribute_values_and_presence():
    assert len(find(PAGE, "button", data_calendar_close=True)) == 2
    assert not find(PAGE, "button", type="reset")
    assert not find(PAGE, "button", data_missing=True)
    assert find(PAGE.decode(), "label", text_is="Location", **{"for": "loc"})


def test_classes_are_a_subset_check():
    assert find(PAGE, "span", classes=("status",))
    assert find(PAGE, "span", classes=("draft", "status"))
    assert not find(PAGE, "span", classes=("status", "error"))


def test_elements_walks_every_element_and_skips_text():
    names = [node.name for node in elements(find(PAGE, "main")[0])]
    assert names == ["main", "h1", "button", "button", "label", "span"]
    assert list(elements("plain text")) == []
