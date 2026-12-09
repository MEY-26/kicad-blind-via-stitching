"""wxPython window: parameters on the left, live preview on the right."""
from __future__ import annotations

import wx

import core
from i18n import get_language, read_preferences, set_language, tr, write_preferences

KIND_KEYS = {'through': 'kind_through', 'blind': 'kind_blind', 'buried': 'kind_buried', 'micro': 'kind_micro'}
DEFAULTS = {
    'net': 'GND', 'diameter': '0.45', 'drill': '0.2', 'spacing_x': '1.5', 'spacing_y': '1.5',
    'pattern': 'square', 'area': 'copper', 'require': 'ends', 'copper_clearance': '0.2',
    'hole_clearance': '0.25', 'edge_clearance': '0.5', 'edge_offset': '0', 'fence_rows': 1,
    'micro': False, 'same_pads': True, 'other_zones': True, 'replace': True,
    'refill_before': False, 'refill_after': True, 'start': 0, 'end': 1,
}


def fmt(nm):
    return f'{nm / core.NM:.4f}'.rstrip('0').rstrip('.')


class Preview(wx.Panel):
    def __init__(self, parent):
        super().__init__(parent, style=wx.BORDER_THEME | wx.FULL_REPAINT_ON_RESIZE)
        self.SetMinSize((420, 380))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.plan = None
        self.found = None
        self.area = None
        self.board = None
        self.diameter = 0
        self.Bind(wx.EVT_PAINT, self.on_paint)

    def show(self, plan, board, diameter):
        self.plan, self.board, self.diameter = plan, board, diameter
        self.found = self.area = None
        self.Refresh()

    def show_found(self, records, board, area=None):
        self.plan, self.found, self.board, self.area = None, records, board, area
        self.Refresh()

    def clear(self):
        self.plan = self.found = None
        self.Refresh()

    def on_paint(self, _event):
        dc = wx.AutoBufferedPaintDC(self)
        dark = wx.SystemSettings.GetAppearance().IsDark()
        dc.SetBackground(wx.Brush(wx.Colour(30, 32, 36) if dark else wx.Colour(250, 250, 250)))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        if gc is None or (self.plan is None and self.found is None):
            return
        w, h = self.GetClientSize()
        if self.board is not None and not self.board.is_empty:
            minx, miny, maxx, maxy = self.board.bounds
        elif self.plan is not None:
            minx, miny, maxx, maxy = self.plan.area.bounds
        elif self.area is not None and not self.area.is_empty:
            minx, miny, maxx, maxy = self.area.bounds
        elif self.found:
            xs, ys = [r.x for r in self.found], [r.y for r in self.found]
            minx, miny, maxx, maxy = min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1
        else:
            return
        scale = min((w - 20) / max(maxx - minx, 1), (h - 20) / max(maxy - miny, 1))
        ox = 10 + ((w - 20) - (maxx - minx) * scale) / 2
        oy = 10 + ((h - 20) - (maxy - miny) * scale) / 2

        def path_for(geom):
            path = gc.CreatePath()
            for poly in core._polygons(geom):
                for ring in [poly.exterior, *poly.interiors]:
                    coords = list(ring.coords)
                    path.MoveToPoint(ox + (coords[0][0] - minx) * scale, oy + (coords[0][1] - miny) * scale)
                    for x, y in coords[1:]:
                        path.AddLineToPoint(ox + (x - minx) * scale, oy + (y - miny) * scale)
                    path.CloseSubpath()
            return path

        if self.board is not None and not self.board.is_empty:
            gc.SetPen(wx.Pen(wx.Colour(200, 170, 60), 1))
            gc.SetBrush(wx.TRANSPARENT_BRUSH)
            gc.DrawPath(path_for(self.board))
        if self.found is not None:
            if self.area is not None and not self.area.is_empty:
                gc.SetPen(wx.Pen(wx.Colour(140, 140, 140), 1))
                gc.SetBrush(wx.Brush(wx.Colour(128, 128, 128, 50)))
                gc.DrawPath(path_for(self.area), wx.ODDEVEN_RULE)
            gc.SetPen(wx.Pen(wx.Colour(150, 20, 20), 1))
            gc.SetBrush(wx.Brush(wx.Colour(225, 50, 50, 210)))
            for rec in self.found:
                r = max(2.0, rec.radius * scale)
                gc.DrawEllipse(ox + (rec.x - minx) * scale - r, oy + (rec.y - miny) * scale - r, 2 * r, 2 * r)
            return
        gc.SetPen(wx.Pen(wx.Colour(140, 140, 140), 1))
        gc.SetBrush(wx.Brush(wx.Colour(128, 128, 128, 60)))
        gc.DrawPath(path_for(self.plan.area), wx.ODDEVEN_RULE)
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.SetBrush(wx.Brush(wx.Colour(60, 180, 90, 70)))
        gc.DrawPath(path_for(self.plan.allowed), wx.ODDEVEN_RULE)
        r = max(1.5, self.diameter / 2 * scale)
        gc.SetPen(wx.Pen(wx.Colour(20, 90, 200) if not dark else wx.Colour(120, 180, 255), 1))
        gc.SetBrush(wx.Brush(wx.Colour(40, 120, 230, 200)))
        for x, y in self.plan.points:
            gc.DrawEllipse(ox + (x - minx) * scale - r, oy + (y - miny) * scale - r, 2 * r, 2 * r)


class MainFrame(wx.Frame):
    def __init__(self, adapter):
        super().__init__(None, title=tr('title') + f' {core.VERSION}',
                         style=wx.DEFAULT_FRAME_STYLE | wx.STAY_ON_TOP)
        self.adapter = adapter
        self.info = adapter.read_info()
        self.prefs = {**DEFAULTS, **read_preferences()}
        self.selection = None
        self.selection_count = 0
        self.planned = None     # (params, plan, model)
        self.labels = []        # (widget, key) for relabelling
        self.choices = []       # (choice, keys)
        self.build()
        self.load_prefs()
        self.relabel()
        self.update_kind()
        self.SetMinSize((900, 640))
        self.Fit()
        self.Centre()
        self.Bind(wx.EVT_CLOSE, self.on_close)

    # --- construction --------------------------------------------------------
    def label(self, parent, key):
        text = wx.StaticText(parent, label=tr(key))
        self.labels.append((text, key))
        return text

    def text(self, parent, name):
        ctrl = wx.TextCtrl(parent, size=(90, -1))
        ctrl.Bind(wx.EVT_TEXT, self.on_change)
        setattr(self, name, ctrl)
        return ctrl

    def choice(self, parent, name, keys):
        ctrl = wx.Choice(parent, choices=[tr(k) for k in keys])
        ctrl.Bind(wx.EVT_CHOICE, self.on_change)
        self.choices.append((ctrl, keys))
        setattr(self, name, ctrl)
        return ctrl

    def check(self, parent, name, key):
        ctrl = wx.CheckBox(parent, label=tr(key))
        ctrl.Bind(wx.EVT_CHECKBOX, self.on_change)
        self.labels.append((ctrl, key))
        setattr(self, name, ctrl)
        return ctrl

    def box(self, parent, key):
        box = wx.StaticBox(parent, label=tr(key))
        self.labels.append((box, key))
        sizer = wx.StaticBoxSizer(box, wx.VERTICAL)
        grid = wx.FlexGridSizer(0, 2, 5, 8)
        grid.AddGrowableCol(1)
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
        return box, sizer, grid

    def build(self):
        panel = wx.Panel(self)
        root = wx.BoxSizer(wx.VERTICAL)
        top = wx.BoxSizer(wx.HORIZONTAL)
        left = wx.BoxSizer(wx.VERTICAL)

        lang = wx.BoxSizer(wx.HORIZONTAL)
        lang.Add(self.label(panel, 'language'), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        self.language = wx.Choice(panel, choices=['English', 'Türkçe'])
        self.language.SetSelection(1 if get_language() == 'tr' else 0)
        self.language.Bind(wx.EVT_CHOICE, self.on_language)
        lang.Add(self.language)
        root.Add(lang, 0, wx.LEFT | wx.TOP, 8)
        self.book = wx.Notebook(panel)
        place = wx.Panel(self.book)

        names = self.info.names
        box, sizer, grid = self.box(place, 'grp_layers')
        grid.Add(self.label(box, 'net'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.net = wx.ComboBox(box, choices=self.info.nets, style=wx.CB_DROPDOWN)
        self.net.Bind(wx.EVT_TEXT, self.on_change)
        self.net.Bind(wx.EVT_COMBOBOX, self.on_change)
        grid.Add(self.net, 1, wx.EXPAND)
        grid.Add(self.label(box, 'start_layer'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.start = wx.Choice(box, choices=names)
        self.start.Bind(wx.EVT_CHOICE, self.on_layers)
        grid.Add(self.start, 1, wx.EXPAND)
        grid.Add(self.label(box, 'end_layer'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.end = wx.Choice(box, choices=names)
        self.end.Bind(wx.EVT_CHOICE, self.on_layers)
        grid.Add(self.end, 1, wx.EXPAND)
        grid.Add(self.label(box, 'via_type'), 0, wx.ALIGN_CENTER_VERTICAL)
        kind = wx.BoxSizer(wx.HORIZONTAL)
        self.kind = wx.StaticText(box, label='')
        self.kind.SetFont(self.kind.GetFont().Bold())
        kind.Add(self.kind, 1, wx.ALIGN_CENTER_VERTICAL)
        kind.Add(self.check(box, 'micro', 'micro'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.micro.Bind(wx.EVT_CHECKBOX, self.on_layers)
        grid.Add(kind, 1, wx.EXPAND)
        left.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        box, sizer, grid = self.box(place, 'grp_via')
        grid.Add(self.label(box, 'diameter'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.text(box, 'diameter'))
        grid.Add(self.label(box, 'drill'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.text(box, 'drill'))
        grid.AddSpacer(0)
        self.netclass = wx.Button(box, label=tr('netclass_defaults'))
        self.labels.append((self.netclass, 'netclass_defaults'))
        self.netclass.Bind(wx.EVT_BUTTON, self.on_netclass)
        grid.Add(self.netclass)
        left.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        box, sizer, grid = self.box(place, 'grp_pattern')
        grid.Add(self.label(box, 'pattern'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice(box, 'pattern', ['pat_' + p for p in core.PATTERNS]), 1, wx.EXPAND)
        grid.Add(self.label(box, 'spacing_x'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.text(box, 'spacing_x'))
        grid.Add(self.label(box, 'spacing_y'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.text(box, 'spacing_y'))
        grid.Add(self.label(box, 'fence_rows'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.fence_rows = wx.SpinCtrl(box, min=1, max=10, initial=1, size=(90, -1))
        self.fence_rows.Bind(wx.EVT_SPINCTRL, self.on_change)
        grid.Add(self.fence_rows)
        grid.Add(self.label(box, 'edge_offset'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.text(box, 'edge_offset'))
        left.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        mid = wx.BoxSizer(wx.VERTICAL)
        box, sizer, grid = self.box(place, 'grp_area')
        grid.Add(self.label(box, 'area'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice(box, 'area', ['area_' + a for a in core.AREAS]), 1, wx.EXPAND)
        grid.Add(self.label(box, 'require'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice(box, 'require', ['req_' + r for r in core.REQUIRE]), 1, wx.EXPAND)
        self.capture = wx.Button(box, label=tr('capture'))
        self.labels.append((self.capture, 'capture'))
        self.capture.Bind(wx.EVT_BUTTON, self.on_capture)
        self.selection_text = wx.StaticText(box, label=tr('selection_none'))
        grid.Add(self.capture)
        grid.Add(self.selection_text, 0, wx.ALIGN_CENTER_VERTICAL)
        mid.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        box, sizer, grid = self.box(place, 'grp_rules')
        for name in ('copper_clearance', 'hole_clearance', 'edge_clearance'):
            grid.Add(self.label(box, name), 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(self.text(box, name))
        mid.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        box = wx.StaticBox(place, label=tr('grp_props'))
        self.labels.append((box, 'grp_props'))
        sizer = wx.StaticBoxSizer(box, wx.VERTICAL)
        grid = wx.FlexGridSizer(0, 3, 4, 6)
        grid.AddGrowableCol(1)
        grid.AddGrowableCol(2)
        grid.AddSpacer(0)
        grid.Add(self.label(box, 'front'))
        grid.Add(self.label(box, 'back'))
        values = ['val_' + v for v in core.PROP_VALUES]
        for kind in ('tenting', 'covering', 'plugging'):
            grid.Add(self.label(box, 'prop_' + kind), 0, wx.ALIGN_CENTER_VERTICAL)
            for side in ('front', 'back'):
                grid.Add(self.choice(box, f'p_{side}_{kind}', values), 1, wx.EXPAND)
        for name in ('capping', 'filling'):
            grid.Add(self.label(box, 'prop_' + name), 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(self.choice(box, 'p_' + name, values), 1, wx.EXPAND)
            grid.AddSpacer(0)
        sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.label(box, 'prop_annular'), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.choice(box, 'p_annular', ['ann_' + a for a in core.ANNULAR]), 1)
        sizer.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        mid.Add(sizer, 0, wx.EXPAND | wx.BOTTOM, 6)

        box = wx.StaticBox(place, label=tr('grp_options'))
        self.labels.append((box, 'grp_options'))
        sizer = wx.StaticBoxSizer(box, wx.VERTICAL)
        for name, key in (('same_pads', 'opt_same_pads'), ('other_zones', 'opt_other_zones'),
                          ('replace', 'opt_replace'), ('refill_before', 'opt_refill_before'),
                          ('refill_after', 'opt_refill_after')):
            sizer.Add(self.check(box, name, key), 0, wx.ALL, 3)
        mid.Add(sizer, 0, wx.EXPAND)

        columns = wx.BoxSizer(wx.HORIZONTAL)
        columns.Add(left, 0, wx.EXPAND | wx.ALL, 6)
        columns.Add(mid, 0, wx.EXPAND | wx.TOP | wx.BOTTOM | wx.RIGHT, 6)
        place_sizer = wx.BoxSizer(wx.VERTICAL)
        place_sizer.Add(columns, 1, wx.EXPAND)
        place_buttons = wx.BoxSizer(wx.HORIZONTAL)
        place_buttons.AddStretchSpacer()
        for name, key, handler in (('preview_btn', 'preview', self.on_preview),
                                   ('place_btn', 'place', self.on_place)):
            button = wx.Button(place, label=tr(key))
            button.Bind(wx.EVT_BUTTON, handler)
            self.labels.append((button, key))
            setattr(self, name, button)
            place_buttons.Add(button, 0, wx.LEFT, 6)
        place_sizer.Add(place_buttons, 0, wx.EXPAND | wx.ALL, 6)
        place.SetSizer(place_sizer)
        self.book.AddPage(place, tr('tab_place'))
        self.book.AddPage(self.build_manage(self.book), tr('tab_manage'))
        self.book.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_page)
        top.Add(self.book, 0, wx.EXPAND | wx.ALL, 8)
        right = wx.BoxSizer(wx.VERTICAL)
        self.preview = Preview(panel)
        right.Add(self.preview, 1, wx.EXPAND)
        self.legend = self.label(panel, 'legend')
        right.Add(self.legend, 0, wx.TOP, 4)
        top.Add(right, 1, wx.EXPAND | wx.TOP | wx.BOTTOM | wx.RIGHT, 8)
        root.Add(top, 1, wx.EXPAND)

        self.status = wx.StaticText(panel, label=tr('status_ready'))
        root.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.AddStretchSpacer()
        self.close_btn = wx.Button(panel, label=tr('close'))
        self.close_btn.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        self.labels.append((self.close_btn, 'close'))
        buttons.Add(self.close_btn, 0, wx.LEFT, 6)
        self.place_btn.Disable()
        root.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        panel.SetSizer(root)
        frame_sizer = wx.BoxSizer(wx.VERTICAL)
        frame_sizer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(frame_sizer)
        self.net.SetToolTip(tr('net'))
        self.netclass.SetToolTip(tr('netclass_tip'))
        self.capture.SetToolTip(tr('capture_tip'))
        self.other_zones.SetToolTip(tr('opt_other_zones_tip'))

    # --- existing vias tab ----------------------------------------------------
    def build_manage(self, book):
        page = wx.Panel(book)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.manage_hint = wx.StaticText(page, label=tr('manage_hint'))
        self.manage_hint.Wrap(560)
        self.labels.append((self.manage_hint, 'manage_hint'))
        sizer.Add(self.manage_hint, 0, wx.ALL, 8)
        box, bsizer, grid = self.box(page, 'grp_filter')
        names = self.info.names
        grid.Add(self.label(box, 'net'), 0, wx.ALIGN_CENTER_VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.m_net = wx.ComboBox(box, choices=self.info.nets, style=wx.CB_DROPDOWN, size=(200, -1))
        self.m_net.Bind(wx.EVT_TEXT, self.on_manage_change)
        self.m_net.Bind(wx.EVT_COMBOBOX, self.on_manage_change)
        row.Add(self.m_net, 1, wx.RIGHT, 8)
        row.Add(self.check(box, 'm_any_net', 'any_net'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(row, 1, wx.EXPAND)
        grid.Add(self.label(box, 'start_layer'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.m_start = wx.Choice(box, choices=names)
        grid.Add(self.m_start, 1, wx.EXPAND)
        grid.Add(self.label(box, 'end_layer'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.m_end = wx.Choice(box, choices=names)
        grid.Add(self.m_end, 1, wx.EXPAND)
        grid.AddSpacer(0)
        grid.Add(self.check(box, 'm_any_span', 'any_span'))
        grid.Add(self.label(box, 'via_type'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice(box, 'm_kind', ['kind_' + k for k in core.KINDS]), 1, wx.EXPAND)
        grid.Add(self.label(box, 'scope'), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice(box, 'm_scope', ['scope_' + k for k in core.SCOPES]), 1, wx.EXPAND)
        self.m_capture = wx.Button(box, label=tr('capture'))
        self.labels.append((self.m_capture, 'capture'))
        self.m_capture.Bind(wx.EVT_BUTTON, self.on_capture)
        self.m_selection_text = wx.StaticText(box, label=tr('selection_none'))
        grid.Add(self.m_capture)
        grid.Add(self.m_selection_text, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.AddSpacer(0)
        grid.Add(self.check(box, 'm_locked', 'include_locked'))
        grid.AddSpacer(0)
        grid.Add(self.check(box, 'm_refill', 'opt_refill_delete'))
        for ctrl in (self.m_start, self.m_end, self.m_kind, self.m_scope):
            ctrl.Unbind(wx.EVT_CHOICE)
            ctrl.Bind(wx.EVT_CHOICE, self.on_manage_change)
        for ctrl in (self.m_any_net, self.m_any_span, self.m_locked):
            ctrl.Unbind(wx.EVT_CHECKBOX)
            ctrl.Bind(wx.EVT_CHECKBOX, self.on_manage_change)
        self.m_refill.Unbind(wx.EVT_CHECKBOX)
        sizer.Add(bsizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.build_changes(page), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.AddStretchSpacer()
        for name, key, handler in (('m_find', 'find', self.on_find),
                                   ('m_select', 'select_pcb', self.on_select),
                                   ('m_update', 'update_found', self.on_update),
                                   ('m_delete', 'delete', self.on_delete)):
            button = wx.Button(page, label=tr(key))
            button.Bind(wx.EVT_BUTTON, handler)
            self.labels.append((button, key))
            setattr(self, name, button)
            buttons.Add(button, 0, wx.LEFT, 6)
        self.m_select.Disable()
        self.m_update.Disable()
        self.m_delete.Disable()
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        page.SetSizer(sizer)
        self.found = None
        self.found_filter = None
        self.found_records = []
        return page

    def build_changes(self, page):
        """Property editor for found vias; every field starts at 'Keep'."""
        box = wx.StaticBox(page, label=tr('grp_changes'))
        self.labels.append((box, 'grp_changes'))
        sizer = wx.StaticBoxSizer(box, wx.VERTICAL)
        size = wx.FlexGridSizer(0, 4, 4, 6)
        size.Add(self.label(box, 'diameter'), 0, wx.ALIGN_CENTER_VERTICAL)
        self.c_diameter = wx.TextCtrl(box, size=(80, -1))
        size.Add(self.c_diameter)
        size.Add(self.label(box, 'drill'), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 12)
        self.c_drill = wx.TextCtrl(box, size=(80, -1))
        size.Add(self.c_drill)
        for ctrl in (self.c_diameter, self.c_drill):
            ctrl.SetHint(tr('keep_hint'))
        sizer.Add(size, 0, wx.ALL, 6)
        grid = wx.FlexGridSizer(0, 3, 4, 6)
        grid.AddGrowableCol(1)
        grid.AddGrowableCol(2)
        grid.AddSpacer(0)
        grid.Add(self.label(box, 'front'))
        grid.Add(self.label(box, 'back'))
        values = ['val_keep'] + ['val_' + v for v in core.PROP_VALUES]
        for kind in ('tenting', 'covering', 'plugging'):
            grid.Add(self.label(box, 'prop_' + kind), 0, wx.ALIGN_CENTER_VERTICAL)
            for side in ('front', 'back'):
                grid.Add(self.choice(box, f'c_{side}_{kind}', values), 1, wx.EXPAND)
        for name in ('capping', 'filling'):
            grid.Add(self.label(box, 'prop_' + name), 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(self.choice(box, 'c_' + name, values), 1, wx.EXPAND)
            grid.AddSpacer(0)
        sizer.Add(grid, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.label(box, 'prop_annular'), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.choice(box, 'c_annular', ['val_keep'] + ['ann_' + a for a in core.ANNULAR]), 1)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 6)
        for name in [*core.VIA_PROPS, 'annular']:
            ctrl = getattr(self, 'c_' + name)
            ctrl.Unbind(wx.EVT_CHOICE)   # editing the change set must not clear the search
            ctrl.SetSelection(0)
        return sizer

    def read_changes(self):
        sizes = {}
        for name, ctrl in (('diameter', self.c_diameter), ('drill', self.c_drill)):
            raw = ctrl.GetValue().strip().replace(',', '.')
            try:
                sizes[name] = core.mm(raw) if raw else None
            except ValueError:
                raise core.StitchError('err_value', field=tr(name)) from None
        props = tuple((name, core.PROP_VALUES[getattr(self, 'c_' + name).GetSelection() - 1])
                      for name in core.VIA_PROPS if getattr(self, 'c_' + name).GetSelection() > 0)
        annular = self.c_annular.GetSelection()
        return core.ViaChanges(sizes['diameter'], sizes['drill'], props,
                               core.ANNULAR[annular - 1] if annular > 0 else core.KEEP)

    def describe_changes(self, changes):
        parts = []
        if changes.diameter is not None:
            parts.append(f"{tr('diameter')}: {fmt(changes.diameter)}")
        if changes.drill is not None:
            parts.append(f"{tr('drill')}: {fmt(changes.drill)}")
        for name, value in changes.props:
            parts.append(f"{tr('prop_' + name)}: {tr('val_' + value)}")
        if changes.annular != core.KEEP:
            parts.append(f"{tr('prop_annular')}: {tr('ann_' + changes.annular)}")
        return '\n'.join('• ' + p for p in parts)

    def on_update(self, _event):
        if not self.found:
            return
        try:
            changes = self.read_changes()
            key = core.check_changes(changes, self.found_records)
            if key:
                raise core.StitchError(key)
        except core.StitchError as error:
            self.error(error)
            return
        if wx.MessageBox(tr('confirm_update', n=len(self.found)) + '\n\n' + self.describe_changes(changes),
                         tr('title'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        try:
            with wx.BusyCursor():
                count = self.adapter.update_vias(self.found, changes)
                if self.m_refill.GetValue():
                    self.status.SetLabel(tr('status_refilling'))
                    self.status.Update()
                    self.adapter.refill_zones()
        except Exception as error:  # noqa: BLE001 - shown to the user
            self.error(error)
            return
        self.on_find()
        self.status.SetLabel(tr('status_updated', n=count))

    def manage_filter(self):
        any_span = self.m_any_span.GetValue()
        start, end = self.m_start.GetSelection(), self.m_end.GetSelection()
        if not any_span and start == end:
            raise core.StitchError('err_span_same')
        net = '' if self.m_any_net.GetValue() else self.m_net.GetValue().strip()
        if not self.m_any_net.GetValue() and not net:
            raise core.StitchError('err_net')
        return core.ViaFilter(net=net, start=-1 if any_span else start, end=-1 if any_span else end,
                              kind=core.KINDS[self.m_kind.GetSelection()],
                              include_locked=self.m_locked.GetValue())

    def update_manage_enabled(self):
        self.m_net.Enable(not self.m_any_net.GetValue())
        self.m_start.Enable(not self.m_any_span.GetValue())
        self.m_end.Enable(not self.m_any_span.GetValue())
        self.m_capture.Enable(core.SCOPES[self.m_scope.GetSelection()] == 'area')

    def on_manage_change(self, _event=None):
        if getattr(self, '_loading', False) or not hasattr(self, 'm_delete'):
            return
        self.update_manage_enabled()
        if self.found is not None:
            self.found = None
            self.preview.clear()
            self.status.SetLabel(tr('status_stale_manage'))
        self.m_select.Disable()
        self.m_update.Disable()
        self.m_delete.Disable()

    def on_page(self, event):
        event.Skip()
        self.planned = None
        self.found = None
        self.preview.clear()
        self.place_btn.Disable()
        self.m_select.Disable()
        self.m_update.Disable()
        self.m_delete.Disable()
        manage = self.book.GetSelection() == 1
        self.legend.SetLabel(tr('legend_manage' if manage else 'legend'))
        self.status.SetLabel(tr('status_manage' if manage else 'status_ready'))

    def describe_filter(self, flt):
        names = self.info.names
        net = flt.net or tr('any_net')
        if flt.start < 0:
            span = tr('any_span')
        else:
            lo, hi = sorted((flt.start, flt.end))
            span = f'{names[lo]} → {names[hi]}'
        return net, span

    def on_find(self, _event=None):
        try:
            with wx.BusyCursor():
                flt = self.manage_filter()
                scope = core.SCOPES[self.m_scope.GetSelection()]
                area = selected = None
                if scope == 'area':
                    if self.selection is None:
                        self.on_capture()
                    if self.selection is None:
                        raise core.StitchError('err_no_selection')
                    area = self.selection
                elif scope == 'selected':
                    selected = self.adapter.selected_via_ids()
                records, objects = self.adapter.read_vias()
                found = core.match_vias(records, flt, area, selected)
                board = self.adapter.board_outline()
        except Exception as error:  # noqa: BLE001 - shown to the user
            self.found = None
            self.preview.clear()
            self.error(error)
            return
        self.found = [objects[r.id] for r in found]
        self.found_records = found
        self.found_filter = flt
        self.preview.show_found(found, board, area)
        net, span = self.describe_filter(flt)
        skipped = 0 if flt.include_locked else len(core.match_vias(
            records, core.ViaFilter(flt.net, flt.start, flt.end, flt.kind, True), area, selected)) - len(found)
        message = (tr('status_found', n=len(found), net=net, span=span) if found
                   else tr('status_none_found', net=net, span=span))
        if skipped:
            message += ' ' + tr('status_locked_skipped', n=skipped)
        self.status.SetLabel(message)
        self.m_select.Enable(bool(found))
        self.m_update.Enable(bool(found))
        self.m_delete.Enable(bool(found))

    def on_select(self, _event):
        if not self.found:
            return
        try:
            self.adapter.select_vias(self.found)
        except Exception as error:  # noqa: BLE001
            self.error(error)
            return
        self.status.SetLabel(tr('status_selected', n=len(self.found)))

    def on_delete(self, _event):
        if not self.found:
            return
        net, span = self.describe_filter(self.found_filter)
        if wx.MessageBox(tr('confirm_delete', n=len(self.found), net=net, span=span), tr('title'),
                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        try:
            with wx.BusyCursor():
                removed = self.adapter.delete_vias(self.found)
                if self.m_refill.GetValue():
                    self.status.SetLabel(tr('status_refilling'))
                    self.status.Update()
                    self.adapter.refill_zones()
        except Exception as error:  # noqa: BLE001
            self.error(error)
            return
        self.found = None
        self.preview.clear()
        self.m_select.Disable()
        self.m_update.Disable()
        self.m_delete.Disable()
        self.status.SetLabel(tr('status_deleted', n=removed))
        self.save_prefs()

    # --- preferences -------------------------------------------------------------
    def load_prefs(self):
        p = self.prefs
        self._loading = True
        nets = self.info.nets
        net = p['net'] if p['net'] in nets else ('GND' if 'GND' in nets else (nets[0] if nets else ''))
        self.net.SetValue(net)
        n = len(self.info.layers)
        start = min(int(p['start']), n - 1)
        end = min(int(p['end']), n - 1)
        if start == end:
            start, end = 0, min(1, n - 1)
        self.start.SetSelection(start)
        self.end.SetSelection(end)
        for name in ('diameter', 'drill', 'spacing_x', 'spacing_y', 'copper_clearance',
                     'hole_clearance', 'edge_clearance', 'edge_offset'):
            getattr(self, name).ChangeValue(str(p[name]))
        for name, values in (('pattern', core.PATTERNS), ('area', core.AREAS), ('require', core.REQUIRE)):
            getattr(self, name).SetSelection(values.index(p[name]) if p[name] in values else 0)
        self.fence_rows.SetValue(int(p['fence_rows']))
        m_net = p.get('m_net') or net
        self.m_net.SetValue(m_net if m_net in nets else net)
        self.m_start.SetSelection(min(int(p.get('m_start', start)), n - 1))
        self.m_end.SetSelection(min(int(p.get('m_end', end)), n - 1))
        self.m_kind.SetSelection(core.KINDS.index(p.get('m_kind')) if p.get('m_kind') in core.KINDS else 0)
        self.m_scope.SetSelection(core.SCOPES.index(p.get('m_scope')) if p.get('m_scope') in core.SCOPES else 0)
        for name, default in (('m_any_net', False), ('m_any_span', False), ('m_locked', False), ('m_refill', True)):
            getattr(self, name).SetValue(bool(p.get(name, default)))
        for name in ('micro', 'same_pads', 'other_zones', 'replace', 'refill_before', 'refill_after'):
            getattr(self, name).SetValue(bool(p[name]))
        for name in core.VIA_PROPS:
            value = p.get(name, 'rules')
            getattr(self, 'p_' + name).SetSelection(
                core.PROP_VALUES.index(value) if value in core.PROP_VALUES else 0)
        annular = p.get('annular', 'keep')
        self.p_annular.SetSelection(core.ANNULAR.index(annular) if annular in core.ANNULAR else 0)
        self._loading = False
        self.update_enabled()
        self.update_manage_enabled()

    def save_prefs(self):
        data = {'language': get_language(), 'net': self.net.GetValue(),
                'start': self.start.GetSelection(), 'end': self.end.GetSelection(),
                'pattern': core.PATTERNS[self.pattern.GetSelection()],
                'area': core.AREAS[self.area.GetSelection()],
                'require': core.REQUIRE[self.require.GetSelection()],
                'fence_rows': self.fence_rows.GetValue(),
                'm_net': self.m_net.GetValue(), 'm_start': self.m_start.GetSelection(),
                'm_end': self.m_end.GetSelection(), 'm_kind': core.KINDS[self.m_kind.GetSelection()],
                'm_scope': core.SCOPES[self.m_scope.GetSelection()]}
        for name in ('m_any_net', 'm_any_span', 'm_locked', 'm_refill'):
            data[name] = getattr(self, name).GetValue()
        for name in ('diameter', 'drill', 'spacing_x', 'spacing_y', 'copper_clearance',
                     'hole_clearance', 'edge_clearance', 'edge_offset'):
            data[name] = getattr(self, name).GetValue()
        for name in ('micro', 'same_pads', 'other_zones', 'replace', 'refill_before', 'refill_after'):
            data[name] = getattr(self, name).GetValue()
        data.update(self.read_props())
        data['annular'] = core.ANNULAR[self.p_annular.GetSelection()]
        write_preferences(data)

    def read_props(self):
        return {name: core.PROP_VALUES[max(getattr(self, 'p_' + name).GetSelection(), 0)]
                for name in core.VIA_PROPS}

    # --- state ----------------------------------------------------------------
    def relabel(self):
        self.SetTitle(tr('title') + f' {core.VERSION}')
        for widget, key in self.labels:
            widget.SetLabel(tr(key))
        for ctrl, keys in self.choices:
            selection = ctrl.GetSelection()
            ctrl.Set([tr(k) for k in keys])
            ctrl.SetSelection(max(selection, 0))
        self.book.SetPageText(0, tr('tab_place'))
        self.book.SetPageText(1, tr('tab_manage'))
        self.manage_hint.Wrap(560)
        for ctrl in (self.c_diameter, self.c_drill):
            ctrl.SetHint(tr('keep_hint'))
        self.update_selection_text()
        self.update_kind()
        self.netclass.SetToolTip(tr('netclass_tip'))
        self.capture.SetToolTip(tr('capture_tip'))
        self.other_zones.SetToolTip(tr('opt_other_zones_tip'))
        manage = self.book.GetSelection() == 1
        self.legend.SetLabel(tr('legend_manage' if manage else 'legend'))
        if self.planned:
            self.show_plan(*self.planned)
        elif manage:
            self.status.SetLabel(tr('status_manage'))
        else:
            self.status.SetLabel(tr('status_ready'))
        self.Layout()

    def update_selection_text(self):
        text = tr('selection_count', n=self.selection_count) if self.selection_count else tr('selection_none')
        self.selection_text.SetLabel(text)
        self.m_selection_text.SetLabel(text)

    def update_kind(self):
        kind = core.via_kind(self.start.GetSelection(), self.end.GetSelection(),
                             len(self.info.layers), self.micro.GetValue())
        self.kind.SetLabel(tr(KIND_KEYS[kind]))

    def update_enabled(self):
        pattern = core.PATTERNS[self.pattern.GetSelection()]
        fence = pattern in ('perimeter', 'perimeter_grid')
        self.spacing_y.Enable(pattern != 'hexagonal')
        self.fence_rows.Enable(fence)
        area = core.AREAS[self.area.GetSelection()]
        self.capture.Enable(area == 'selection')

    def invalidate(self):
        if self.planned:
            self.planned = None
            self.preview.clear()
            self.status.SetLabel(tr('status_stale'))
        self.place_btn.Disable()

    def on_change(self, _event=None):
        if getattr(self, '_loading', False):
            return
        self.update_enabled()
        self.invalidate()

    def on_layers(self, event):
        self.update_kind()
        self.on_change(event)

    def on_language(self, _event):
        set_language('tr' if self.language.GetSelection() == 1 else 'en')
        self.relabel()
        self.save_prefs()

    # --- parameters -------------------------------------------------------------
    def read_params(self):
        values = {}
        for name in ('diameter', 'drill', 'spacing_x', 'spacing_y', 'copper_clearance',
                     'hole_clearance', 'edge_clearance', 'edge_offset'):
            raw = getattr(self, name).GetValue().strip().replace(',', '.')
            try:
                values[name] = core.mm(raw)
            except ValueError:
                raise core.StitchError('err_value', field=tr(name)) from None
        pattern = core.PATTERNS[self.pattern.GetSelection()]
        if pattern == 'hexagonal':
            values['spacing_y'] = values['spacing_x']
        return core.Params(
            net=self.net.GetValue().strip(), start=self.start.GetSelection(),
            end=self.end.GetSelection(), pattern=pattern,
            area=core.AREAS[self.area.GetSelection()],
            require=core.REQUIRE[self.require.GetSelection()],
            fence_rows=self.fence_rows.GetValue(), micro=self.micro.GetValue(),
            avoid_same_net_pads=self.same_pads.GetValue(),
            avoid_other_zones=self.other_zones.GetValue(),
            origin=self.info.origin, props=tuple(sorted(self.read_props().items())),
            annular=core.ANNULAR[max(self.p_annular.GetSelection(), 0)], **values)

    def error(self, error):
        if isinstance(error, core.StitchError):
            values = dict(error.values)
            if 'layers' in values:
                values['layers'] = ', '.join(self.info.names[i] for i in values['layers'])
            values.setdefault('net', self.net.GetValue())
            message = tr(error.key, **values)
        else:
            message = str(error)
        self.status.SetLabel(message.split('\n')[0])
        wx.MessageBox(message, tr('title'), wx.OK | wx.ICON_WARNING, self)

    def compute(self, params, refill=False):
        selection = self.selection
        if params.area == 'selection' and selection is None:
            self.on_capture()
            selection = self.selection
        model = self.adapter.build_model(params, refill=refill, replace=self.replace.GetValue())
        return core.plan(model, params, selection), model

    def show_plan(self, params, plan, model):
        names = self.info.names
        lo, hi = sorted((params.start, params.end))
        self.status.SetLabel(tr('status_plan', n=len(plan.points), kind=self.kind_word(plan.via_kind),
                                start=names[lo], end=names[hi], net=params.net,
                                blocked=plan.candidates - len(plan.points)))
        self.preview.show(plan, model.board, params.diameter)

    def kind_word(self, kind):
        word = tr(KIND_KEYS[kind])
        return word if get_language() == 'tr' else word.lower()

    # --- actions ------------------------------------------------------------------
    def on_netclass(self, _event):
        try:
            defaults = self.adapter.netclass_defaults(self.net.GetValue().strip())
        except Exception as error:  # noqa: BLE001 - shown to the user
            self.error(error)
            return
        if not defaults:
            return
        d, dr, md, mdr, clearance = defaults
        if self.micro.GetValue() and md and mdr:
            d, dr = md, mdr
        if d:
            self.diameter.SetValue(fmt(d))
        if dr:
            self.drill.SetValue(fmt(dr))
        if clearance:
            self.copper_clearance.SetValue(fmt(clearance))

    def on_capture(self, _event=None):
        try:
            area, count = self.adapter.selection_area()
        except Exception as error:  # noqa: BLE001
            self.error(error)
            return
        self.selection = area if count else None
        self.selection_count = count
        self.update_selection_text()
        self.invalidate()
        self.on_manage_change()

    def on_preview(self, _event=None):
        self.status.SetLabel(tr('status_working'))
        self.status.Update()
        try:
            with wx.BusyCursor():
                params = self.read_params()
                plan, model = self.compute(params, refill=self.refill_before.GetValue())
        except Exception as error:  # noqa: BLE001
            self.planned = None
            self.preview.clear()
            self.place_btn.Disable()
            self.error(error)
            return
        self.planned = (params, plan, model)
        self.show_plan(params, plan, model)
        for key, values in plan.warnings:
            wx.MessageBox(tr(key, **values), tr('title'), wx.OK | wx.ICON_INFORMATION, self)
        self.place_btn.Enable()
        self.save_prefs()

    def on_place(self, _event):
        if not self.planned:
            return
        params, plan, _model = self.planned
        names = self.info.names
        lo, hi = sorted((params.start, params.end))
        try:
            with wx.BusyCursor():
                if self.read_params() != params:
                    raise core.StitchError('err_board_changed')
                fresh, model = self.compute(params)
            if sorted(fresh.points) != sorted(plan.points):
                self.planned = (params, fresh, model)
                self.show_plan(params, fresh, model)
                raise core.StitchError('err_board_changed')
        except Exception as error:  # noqa: BLE001
            self.error(error)
            return
        question = tr('confirm_place', n=len(plan.points), kind=self.kind_word(plan.via_kind),
                      start=names[lo], end=names[hi], net=params.net)
        if len(plan.points) > 2000:
            question += '\n\n' + tr('warn_many', n=len(plan.points))
        if wx.MessageBox(question, tr('title'), wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return
        try:
            with wx.BusyCursor():
                placed, removed, group, group_error, grouped_separately = self.adapter.place(
                    params, plan, self.replace.GetValue()
                )
                if self.refill_after.GetValue():
                    self.status.SetLabel(tr('status_refilling'))
                    self.status.Update()
                    self.adapter.refill_zones()
        except Exception as error:  # noqa: BLE001
            self.error(error)
            return
        if group:
            key = 'status_placed_separate_group' if grouped_separately else 'status_placed'
            message = tr(key, n=placed, group=group)
        else:
            message = tr('status_placed_ungrouped', n=placed, error=group_error)
        if removed:
            message += ' ' + tr('status_removed', n=removed)
        self.planned = None
        self.place_btn.Disable()
        self.status.SetLabel(message)
        self.save_prefs()

    def on_close(self, event):
        self.save_prefs()
        event.Skip()
