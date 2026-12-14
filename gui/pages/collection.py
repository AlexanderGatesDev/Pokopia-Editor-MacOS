from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QSpinBox, QVBoxLayout, QWidget)

import pokopia_save as ps
from gui import theme as T
from gui import widgets as W
from gui.pages.base import Page

KINDS = (('dex', 'Pokédex', 'people', 'Register all'),
         ('habitat', 'Habitats', 'map', 'Mark all built'),
         ('recipe', 'Crafting', 'layers', 'Learn all'),
         ('cooking', 'Cooking', 'gift', 'Learn all'),
         ('frame', 'Photo frames', 'photo', 'Unlock all'),
         ('filter', 'Photo filters', 'camera', 'Unlock all'),
         ('item', 'Item list', 'bag', 'Mark all obtained'),
         ('record', 'Human Records', 'list', 'Collect all'),
         ('artifact', 'Ancient Artifacts', 'pin', 'Collect all'),
         ('photoop', 'Highlight Reel', 'play', 'Complete all'))
PARTIAL = {'dex': 'Mark seen', 'habitat': 'Mark discovered'}
COMPLETE = {'dex': 'Register', 'habitat': 'Mark built', 'recipe': 'Learn', 'cooking': 'Learn', 'frame': 'Unlock',
            'filter': 'Unlock', 'item': 'Mark obtained', 'record': 'Collect', 'artifact': 'Collect',
            'photoop': 'Complete'}
ICON = 30


class KindRow(QFrame):
    """One collection in the list on the left: name, count and progress; click to browse it."""

    def __init__(self, title, glyph, on_click):
        super().__init__()
        self.on_click = on_click
        self.setObjectName('ClickCard')
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 8)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(T.glyph_pixmap(glyph, 15, T.P['accent']))
        top.addWidget(ic)
        self.name = W.label(title, 'h3')
        top.addWidget(self.name, 1)
        self.count = W.label('', 'small')
        top.addWidget(self.count)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)

    def set_selected(self, on):
        self.setStyleSheet(f'QFrame#ClickCard {{ background: {T.P["sel"]}; border-color: {T.P["accent"]}; }}' if on else '')

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.on_click()


class CollectionPage(Page):
    title, nav, glyph = 'Collection', 'Collection', T.G['star']
    subtitle = 'Pokédex, habitats, recipes, items, records, artifacts, photo styles, upgrades'
    scrollable = True

    def build(self):
        lay = QVBoxLayout(self.root)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(14)
        self.kind, self.filled = 'dex', None

        # left: every collection with its progress; right: the chosen one's entries
        row = QHBoxLayout()
        row.setSpacing(14)
        side = W.Card('Collections', None, T.G['star'], padding=12, spacing=6)
        side.setFixedWidth(300)
        self.sum = {}
        for kind, title, glyph, _ in KINDS:
            r = KindRow(title, T.G[glyph], lambda k=kind: self.set_kind(k))
            side.body.addWidget(r)
            self.sum[kind] = r
        side.body.addStretch(1)
        self.all_btn = W.button('Unlock everything', T.G['unlock'], self.unlock_everything,
                                tip='Complete every collection (upgrades and Life Coins are below)')
        side.body.addWidget(self.all_btn)
        row.addWidget(side)

        br = W.Card('Pokédex', '', T.G['list'])
        self.browse = br
        self.kind_all = W.button('Register all', T.G['unlock'], lambda: self.unlock_all(self.kind))
        br.actions.addWidget(self.kind_all)
        self.q = W.SearchField('Search this list')
        self.q.textChanged.connect(lambda *_: self.fill())
        self.missing = W.chip('Missing only', slot=self.fill)
        br.body.addLayout(W.hbox(self.q, self.missing))
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setUniformItemSizes(True)
        self.list.setIconSize(QSize(ICON, ICON))
        self.list.setStyleSheet('QListWidget::item { padding: 3px 8px; border-radius: 8px; border: none; margin: 0; }'
                                f'QListWidget::item:selected {{ background: {T.P["sel"]}; color: {T.P["text"]}; }}'
                                f'QListWidget::item:hover:!selected {{ background: {T.P["tilehi"]}; }}')
        self.list.itemSelectionChanged.connect(self.update_buttons)
        self.list.itemDoubleClicked.connect(lambda *_: self.unlock_selected(False))
        br.body.addWidget(self.list, 1)
        self.b_full = W.button('Unlock', T.G['unlock'], lambda: self.unlock_selected(False), accent=True)
        self.b_part = W.button('Mark seen', T.G['check'], lambda: self.unlock_selected(True))
        self.sel_lbl = W.label('', 'muted')
        br.body.addLayout(W.hbox(self.sel_lbl, 1, self.b_part, self.b_full))
        row.addWidget(br, 1)
        holder = QWidget()
        holder.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        holder.setFixedHeight(10 * 52 + 120)       # the whole collection list, without scrolling
        lay.addWidget(holder)

        # upgrades (function flags)
        up = W.Card('Upgrades & features', 'Bag, PP, Jump, painting, PC  ·  Also switches on what each needs',
                    T.G['flag'])
        g = QGridLayout()
        g.setHorizontalSpacing(28)
        g.setVerticalSpacing(4)
        self.up_w = {}
        for n, (key, (label, _, _)) in enumerate(ps.UPGRADES.items()):
            row = W.ToggleRow(label)
            row.toggle.toggled.connect(lambda on, k=key: self.toggle_upgrade(k, on))
            g.addWidget(row, n // 4, n % 4)
            self.up_w[key] = row
        up.body.addLayout(g)
        self.up_all = W.button('Switch all on', T.G['unlock'], self.all_upgrades)
        up.actions.addWidget(self.up_all)
        up.body.addWidget(W.bullets(['Story switches the game sets itself; not checked in game',
                                     'Keep a backup  ·  Switch one off if something looks wrong'], 'small'))
        lay.addWidget(up)

        co = W.Card('Life Coins', '', T.G['gift'])
        self.coins_card = co
        self.coins = QSpinBox()
        self.coins.setRange(0, ps.COINS_MAX)
        self.coins.setSingleStep(1000)
        self.coins.setGroupSeparatorShown(True)
        self.coins.setFixedWidth(130)
        co.actions.addWidget(self.coins)
        co.actions.addWidget(W.button('Set', T.G['check'], self.set_coins))
        co.actions.addWidget(W.button('Max', slot=lambda: (self.coins.setValue(ps.COINS_MAX), self.set_coins())))
        lay.addWidget(co)

        lay.addWidget(W.bullets([
            'Bubbly Basin and Dazzling have their own tabs in the game, so the game\'s totals look lower',
            'Items: fills the item list, not your bag',
            'Pokémon: fills the Pokédex; nobody moves in',
            'Habitats: marked built, nothing placed on the island',
            'Highlight Reel entries get no photo',
            'Lists only gain entries: Undo takes them back']))
        lay.addStretch(1)
        self.sum['dex'].set_selected(True)

    # ---------- state ----------
    def refresh(self):
        c = self.c
        if not c:
            return
        left = 0
        for kind, title, _, _ in KINDS:
            r = self.sum[kind]
            total = len(c.entries(kind))
            full, part = c.collection_count(kind), c.collection_count(kind, 1)
            _, pname, fname = ps.COLLECTION_INFO[kind]
            extra = f' · {part - full} {pname}' if part > full and pname else ''
            r.count.setText(f'{full} / {total}')
            r.setToolTip(f'{full} of {total} {fname}{extra}')
            r.bar.setRange(0, total)
            r.bar.setValue(full)
            left += total - full
        self.all_btn.setEnabled(left > 0)
        for key, row in self.up_w.items():
            row.setVisible(key in c.upgrade_keys())
            row.toggle.set_quiet(c.upgrade(key))
        self.up_all.setEnabled(not all(c.upgrade(k) for k in c.upgrade_keys()))
        self.coins_card.set_subtitle(f'{c.coins:,} in the save')
        self.coins.setValue(max(0, min(ps.COINS_MAX, c.coins)))
        self.fill()

    def icon(self, kind, i):
        a = self.app.assets
        if kind == 'dex':
            r = ps.DEX_RESIDENT[i] if i < len(ps.DEX_RESIDENT) else 0
            pm = a.villager(r, ICON) if r else None
        elif ps.collection_item(kind, i):
            pm = a.item(ps.collection_item(kind, i), ICON)
        else:
            pm = None
        return QIcon(pm) if pm else None

    def set_kind(self, kind):
        self.kind = kind
        for k, r in self.sum.items():
            r.set_selected(k == kind)
        self.q.clear()
        self.fill()

    def fill(self):
        c = self.c
        if not c:
            return
        kind = self.kind
        _, pname, fname = ps.COLLECTION_INFO[kind]
        text = self.q.text().strip().lower()
        keep = {it.data(Qt.UserRole) for it in self.list.selectedItems()} if self.filled == kind else set()
        scroll = self.list.verticalScrollBar().value() if self.filled == kind else 0
        self.list.blockSignals(True)
        self.list.clear()
        for i, name in c.entries(kind):
            st = c.collection_state(kind, i)
            if (self.missing.isChecked() and st == 2) or (text and text not in name.lower()):
                continue
            num = f'#{i:03}  ' if kind in ('dex', 'habitat') else ''
            status = fname if st == 2 else pname if st == 1 else '—'
            it = QListWidgetItem(f'{num}{name}    ·    {status}')
            it.setData(Qt.UserRole, i)
            ic = self.icon(kind, i)
            if ic:
                it.setIcon(ic)
            if st == 0:
                it.setForeground(QColor(T.P['muted']))
            elif st == 2:
                it.setForeground(QColor(T.P['accent']))
            self.list.addItem(it)
            if i in keep:
                it.setSelected(True)
        self.list.blockSignals(False)
        self.list.verticalScrollBar().setValue(scroll)
        self.filled = kind
        total = len(c.entries(kind))
        full, part = c.collection_count(kind), c.collection_count(kind, 1)
        extra = f' · {part - full} {pname}' if part > full and pname else ''
        title = dict((k, t) for k, t, _, _ in KINDS)[kind]
        self.browse.title_lbl.setText(title)
        self.browse.set_subtitle(f'{full} of {total} {fname}{extra} · showing {self.list.count()}  ·  '
                                 'Ctrl / Shift: several  ·  Double-click: mark')
        self.kind_all.setText(dict((k, a) for k, _, _, a in KINDS)[kind])
        self.kind_all.setEnabled(full < total)
        self.update_buttons()

    def selected(self):
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def update_buttons(self):
        c, kind, ids = self.c, self.kind, self.selected()
        self.b_full.setText(COMPLETE[kind])
        self.b_part.setVisible(kind in PARTIAL)
        self.b_part.setText(PARTIAL.get(kind, ''))
        states = [c.collection_state(kind, i) for i in ids] if c else []
        self.b_full.setEnabled(any(s < 2 for s in states))
        self.b_part.setEnabled(any(s < 1 for s in states))
        self.sel_lbl.setText(f'{len(ids)} selected' if ids else '')

    # ---------- edits ----------
    def unlock_all(self, kind):
        title = ps.COLLECTION_INFO[kind][0]
        self.app.do(f'Complete {title}', lambda: self.c.unlock_collection(kind))

    def unlock_everything(self):
        self.app.do('Unlock everything', lambda: [self.c.unlock_collection(k) for k in ps.COLLECTION])

    def unlock_selected(self, partial):
        ids, kind = self.selected(), self.kind
        if not ids or not self.app.need():
            return
        names = dict(ps.COLLECTION[kind])
        what = names[ids[0]] if len(ids) == 1 else f'{len(ids)} entries'
        verb = (PARTIAL if partial else COMPLETE)[kind]
        self.app.do(f'{verb}: {what}', lambda: self.c.unlock_collection(kind, ids, partial))

    def toggle_upgrade(self, key, on):
        if not self.app.need():
            return
        label = ps.UPGRADES[key][0]
        self.app.do(f'{label}: {"on" if on else "off"}', lambda: self.c.set_upgrade(key, on))

    def all_upgrades(self):
        self.app.do('Switch all upgrades on', lambda: [self.c.set_upgrade(k) for k in self.c.upgrade_keys()])

    def set_coins(self):
        v = self.coins.value()
        if self.app.need() and v != self.c.coins:
            def go():
                self.c.coins = v
            self.app.do(f'Life Coins: {v:,}', go)
