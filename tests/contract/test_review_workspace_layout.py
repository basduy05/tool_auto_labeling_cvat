"""Validate the shared XML/prelabel and ACE workspace tree after moving controls."""
from html.parser import HTMLParser
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract
SOURCE = Path(__file__).resolve().parents[2] / 'web_client/src/ui/layout.js.part'


class Tree(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.stack, self.ids = [], {}
        self.feed(html)
        assert not self.stack, self.stack

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            assert attrs['id'] not in self.ids, attrs['id']
            self.ids[attrs['id']] = (attrs, list(self.stack))
        if tag not in {'input', 'img', 'br', 'hr', 'meta', 'link'}:
            self.stack.append((tag, attrs))

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1][0] == tag, (tag, self.stack[-3:])
        self.stack.pop()


def test_preview_and_actions_are_sibling_columns_with_unique_controls():
    source = SOURCE.read_text(encoding='utf-8')
    html = source.split('root.innerHTML = `', 1)[1].split('`;', 1)[0]
    tree = Tree(html)
    for prefix in ('ace', 'ops'):
        _, preview = tree.ids[f'autocvat-{prefix}-canvas']
        _, actions = tree.ids[f'autocvat-{prefix}-boxes']
        preview_column = next(a for _, a in preview if a.get('class') == 'review-preview')
        action_column = next(a for _, a in actions if a.get('class') == 'review-sidebar')
        assert preview_column != action_column
        assert [a for _, a in preview if a.get('class') == 'review-workspace'] == [
            a for _, a in actions if a.get('class') == 'review-workspace']
    attrs, ancestors = tree.ids['autocvat-model']
    advanced = next(a for tag, a in ancestors if tag == 'details' and a.get('id') == 'autocvat-predict-advanced')
    assert 'open' not in advanced
    assert 'autocvat-ops-model-status' in tree.ids


def test_wide_default_has_small_screen_fallback():
    source = SOURCE.read_text(encoding='utf-8')
    assert "root.dataset.wide = 'true'" in source
    assert '@media (max-width:900px)' in source
    assert 'minmax(0,1.4fr) minmax(340px,1fr)' in source
    for edge in ('n','s','e','w','nw','ne','sw','se'):
        assert f'id="autocvat-resize-{edge}"' in source
    assert 'height:auto !important' in source
