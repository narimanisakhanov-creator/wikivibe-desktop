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

    dashboard = desktop.dashboard
    dashboard.get_parent().set_current_page(1)
    dashboard.key.set_active_id('42')
    dashboard.period.set_active_id('Custom dates')
    dashboard.fields[0].set_text('invalid')
    dashboard.run.clicked()
    assert 'YYYY' in dashboard.notice.get_text() or 'ГГГГ' in dashboard.notice.get_text()
    dashboard.theme.set_active_id('White')
    dashboard.compact.set_active(True)
    dashboard.columns.set_active_id('1')
    dashboard.visible_cards['tokens'].set_active(False)
    desktop.show_account()
    assert not desktop.brand.get_visible()
    assert not dashboard.values['tokens'].get_parent().get_parent().get_visible()
    assert dashboard.grid.get_max_children_per_line() == 1
    assert 'fixture-team' not in dashboard.path.read_text()
    dashboard.render({'cost': 1.5, 'requests': 0}, 'start', 'end')
    assert dashboard.values['cost'].get_text() == '$1.50'
    assert dashboard.values['requests'].get_text() == '0'
    assert dashboard.values['tokens'].get_text() == '—'
    desktop.account.name = None
    desktop.account.wallet = None
    desktop.sync()
    assert dashboard.values['cost'].get_text() == '—'
