"""Xfce Generic Monitor output from the running desktop's session bus."""
import json
import os
import shlex
import shutil
import time
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from gi.repository import Gio, GLib
from i18n import tr

METRICS = {'balance': 'Balance', 'bonus': 'Bonus', 'today': 'Expenses today',
           'month': 'Expenses this month', 'requests': 'Requests today',
           'tokens': 'Tokens today', 'forecast': 'Balance forecast', 'speed': 'Model speed (TPS)'}


def panel_output():
    # Do not start the application or contact the API when the panel polls.
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync('dev.wikivibe.Desktop', '/dev/wikivibe/Desktop',
                              'org.gtk.Actions', 'Describe', GLib.Variant('(s)', ('indicator',)),
                              GLib.VariantType.new('((bgav))'), Gio.DBusCallFlags.NO_AUTO_START, 1500, None)
        text, points = reply.unpack()[0][2][0]
    except GLib.Error:
        text, points = '', 13
    icon = '<icon>dev.wikivibe.Desktop</icon><iconclick>wikivibe-linux</iconclick>'
    return icon + (f'<txt><span size="{points}pt">{escape(text)}</span></txt>' if text else '')


def number(value, short):
    if short:
        for divisor, unit in ((10**9, 'B'), (10**6, 'M'), (1000, 'K')):
            if value >= divisor:
                return f'{value / divisor:.1f}'.removesuffix('.0') + unit
    return f'{value:,}'


class Indicator:
    def __init__(self, desktop, speeds):
        from gi.repository import Gtk
        self.desktop = desktop
        self.store = speeds.store
        self.path = desktop.home / '.config/wikivibe/indicator.json'
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        keys = data.get('metrics')
        self.metrics = list(dict.fromkeys(k for k in keys if isinstance(k, str) and k in METRICS)) if isinstance(keys, list) else []
        self.model = data.get('model') if isinstance(data.get('model'), str) else None
        self.values = {}
        self.wallet = None
        self.action = Gio.SimpleAction.new_stateful('indicator', None, GLib.Variant('(si)', ('', 13)))
        self.action.set_enabled(False)
        desktop.add_action(self.action)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        desktop.dashboard.settings.pack_start(self.box, False, False, 0)
        self.box.add(Gtk.Label(label=tr('Panel indicator'), xalign=0))
        self.box.add(Gtk.Label(label=tr('Choose metrics in display order.'), xalign=0, wrap=True))
        grid = Gtk.Grid(column_spacing=18, row_spacing=4)
        self.box.add(grid)
        self.buttons = {}
        for i, (key, title) in enumerate(METRICS.items()):
            button = Gtk.CheckButton.new_with_label(tr(title))
            button.set_active(key in self.metrics)
            button.connect('toggled', self.toggle, key)
            grid.attach(button, i % 2, i // 2, 1, 1)
            self.buttons[key] = button
        line = Gtk.Box(spacing=8)
        self.box.add(line)
        self.labels = Gtk.CheckButton.new_with_label(tr('Show labels'))
        self.short = Gtk.CheckButton.new_with_label(tr('Short numbers'))
        for control, key in [(self.labels, 'labels'), (self.short, 'short')]:
            control.set_active(data.get(key) is not False)
            control.connect('toggled', self.save)
            line.add(control)
        self.size = Gtk.SpinButton.new_with_range(10, 16, 1)
        size = data.get('size')
        self.size.set_value(size if type(size) is int and 10 <= size <= 16 else 13)
        self.size.connect('value-changed', self.save)
        line.add(Gtk.Label(label=tr('Font size')))
        line.add(self.size)
        reset = Gtk.Button(label=tr('Icon only'))
        reset.connect('clicked', self.reset)
        line.add(reset)
        self.models = Gtk.ComboBoxText()
        self.model_handler = self.models.connect('changed', self.select_model)
        self.box.add(self.models)
        self.preview = Gtk.Label(xalign=0, wrap=True, selectable=True, max_width_chars=50)
        self.box.add(self.preview)
        self.available = None
        speeds.on_readings = self.refresh_models
        self.refresh_models()
        if shutil.which('xfce4-panel') and Path('/usr/share/xfce4/panel/plugins/genmon.desktop').exists():
            add = Gtk.Button(label=tr('Add to Xfce panel'))
            add.connect('clicked', self.add_monitor)
            self.box.add(add)
            self.box.add(Gtk.Label(label=tr('In Generic Monitor properties, turn off the label and paste this command.'), wrap=True, xalign=0))
            self.command = Gtk.Entry(editable=False)
            self.command.set_text(shlex.join([os.environ.get('APPIMAGE') or 'wikivibe-linux', '--panel']))
            self.box.add(self.command)

    def add_monitor(self, *_):
        from gi.repository import Gdk, Gtk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.command.get_text(), -1)
        Gio.Subprocess.new(['xfce4-panel', '--add=genmon'], Gio.SubprocessFlags.NONE)

    def refresh_models(self):
        models = [(key, self.store.models.get(key, key)) for key in self.store.selected]
        if self.available != models:
            self.available = models
            self.models.handler_block(self.model_handler)
            self.models.remove_all()
            self.models.append('', tr('First selected model'))
            for key, name in models:
                self.models.append(key, name)
            self.models.set_active_id(self.model if self.model in self.store.selected else '')
            self.models.handler_unblock(self.model_handler)
        self.render()

    def select_model(self, combo):
        if combo.get_active() >= 0:
            self.model = combo.get_active_id() or None
            self.save()

    def toggle(self, button, key):
        if button.get_active():
            self.metrics.append(key)
        else:
            self.metrics.remove(key)
        self.save()
        self.desktop.hover.sync(button)

    def reset(self, *_):
        for key in self.metrics.copy():
            self.buttons[key].set_active(False)

    def save(self, *_):
        self.render()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile('w', dir=self.path.parent, delete=False) as out:
                json.dump(dict(metrics=self.metrics, labels=self.labels.get_active(), short=self.short.get_active(),
                               size=self.size.get_value_as_int(), model=self.model), out)
            Path(out.name).replace(self.path)
        except OSError:
            self.desktop.status.set_text(tr('Could not save settings.'))

    def update(self, wallet, values):
        self.wallet, self.values = wallet, values
        self.render()

    def render(self):
        wallet = self.wallet
        labels = self.labels.get_active()
        parts = []
        for key in self.metrics:
            value = self.values.get(key)
            text = '—'
            if key == 'speed':
                model = self.model if self.model in self.store.selected else next(iter(self.store.selected), None)
                reading = self.store.readings.get(model)
                if (self.store.enabled and not self.store.catalog_failed and model not in self.store.failed
                        and reading and reading.fresh(time.time()) and reading.samples and reading.tps is not None):
                    text = f'{reading.tps:.1f}'
                if labels:
                    text += ' TPS'
            elif wallet is not None:
                if key == 'balance':
                    text = wallet.amount(wallet.regular)
                elif key == 'bonus' and wallet.bonus is not None:
                    text = '+' + wallet.amount(wallet.bonus)
                elif value is not None:
                    if key in ('today', 'month'):
                        text = '−' + wallet.amount(value)
                    elif key == 'forecast':
                        text = tr('{days} days', days=f'{value:.1f}') if labels else f'{value:.1f}'
                    else:
                        text = number(value, self.short.get_active())
            if labels and key not in ('speed', 'forecast'):
                text = tr(METRICS[key]) + ' ' + text
            parts.append(text)
        text = '  ·  '.join(parts)
        size = self.size.get_value_as_int()
        self.preview.set_markup(f'<span size="{size}pt">{escape(text or tr("Icon only"))}</span>')
        self.action.set_state(GLib.Variant('(si)', (text, size)))
