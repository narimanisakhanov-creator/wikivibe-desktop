"""Run from the extracted package under Xvfb; no keyring or network access."""
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app import Desktop, GLib
from client import Api, Session, Wallet


class Store:
    def is_blocked(self):
        return False

    def load(self):
        return Session('fixture-access', 'fixture-refresh', time.time() + 3600)


class Panel(Api):
    def account(self, session):
        return 'Fixture'

    def wallet(self, session):
        return Wallet(1, None, None, 'USD', '$')

    def panel(self, path, **kwargs):
        scope = parse_qs(urlsplit(path).query)['scope'][0]
        items = []
        if scope == 'team':
            items.append(dict(id=42, name='Engineering', key='fixture-team', status='active'))
        return dict(pages=1, items=items)


with tempfile.TemporaryDirectory() as home:
    desktop = Desktop(api=Panel(), store=Store(), home=Path(home))
    desktop.register(None)
    desktop.activate()
    desktop.show_account()
    context = GLib.MainContext.default()
    while desktop.busy:
        context.iteration(True)
    assert desktop.load_keys.get_sensitive(), desktop.status.get_text()
    desktop.load_keys.clicked()
    while desktop.busy:
        context.iteration(True)
    assert desktop.selected_key() and desktop.selected_key().id == 42, desktop.status.get_text()
    assert 'Engineering' in desktop.key.get_active_text()
    assert 'fixture-team' not in desktop.key.get_active_text()
    assert desktop.model_button.get_sensitive()
