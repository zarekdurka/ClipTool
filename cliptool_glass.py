"""Paint the ClipTool navigation, toolbar and tray glass surfaces."""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from math import cos, exp, sin, tau
import ctypes
from ctypes import wintypes


class _WindowPos(ctypes.Structure):
    _fields_ = [('hwnd', wintypes.HWND), ('after', wintypes.HWND),
                ('x', ctypes.c_int), ('y', ctypes.c_int),
                ('cx', ctypes.c_int), ('cy', ctypes.c_int), ('flags', wintypes.UINT)]


def is_light():
    return W.QApplication.palette().color(G.QPalette.ColorRole.Window).lightness() > 127


def draw_chevron(painter, center, angle=0, enabled=True):
    painter.save()
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    painter.translate(center)
    painter.rotate(angle)
    color = G.QColor('#686577' if is_light() else '#b9aecb')
    if not enabled:
        color.setAlphaF(.45)
    painter.setPen(G.QPen(color, 1.7, C.Qt.PenStyle.SolidLine,
                          C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([C.QPointF(-2, -4), C.QPointF(2, 0), C.QPointF(-2, 4)])
    painter.restore()


def _glow(painter, center, radius, color, strength):
    tint = G.QColor(color)
    tint.setAlpha(strength)
    clear = G.QColor(tint)
    clear.setAlpha(0)
    gradient = G.QRadialGradient(center, radius)
    gradient.setColorAt(0, tint)
    gradient.setColorAt(1, clear)
    painter.fillRect(painter.clipBoundingRect(), gradient)


class GlassArtwork:
    """Retain the static artwork per size, DPI and theme. No live backdrop capture."""

    def __init__(self, surface, rail_width=0):
        self.surface = surface
        self.rail_width = rail_width
        self.key = None
        self.layer = None

    def draw(self, widget, painter, light, square=False):
        size = widget.size()
        if size.isEmpty():
            return
        dpr = widget.devicePixelRatioF()
        key = size, dpr, light, square
        if key != self.key:
            self.key = key
            self.layer = G.QPixmap((C.QSizeF(size) * dpr).toSize())
            self.layer.setDevicePixelRatio(dpr)
            self.layer.fill(C.Qt.GlobalColor.transparent)
            layer_painter = G.QPainter(self.layer)
            rect = C.QRectF(widget.rect())
            if self.surface == 'window':
                self._render_window(layer_painter, rect, light, square)
            elif self.surface in ('feature', 'libraryHeader'):
                self._render_feature(layer_painter, rect, light)
            else:
                self._render(layer_painter, rect, light)
            layer_painter.end()
        painter.drawPixmap(0, 0, self.layer)

    def _render_window(self, painter, rect, light, square):
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r = rect if square else rect.adjusted(.65, .65, -.65, -.65)
        w, h = r.width(), r.height()
        rail = self.rail_width
        shape = G.QPainterPath()
        shape.addRoundedRect(r, 0 if square else 19, 0 if square else 19)
        painter.save()
        painter.setClipPath(shape)

        # Paper beneath the glass stays nearly neutral where the settings are read.
        paper = G.QLinearGradient(0, 0, w * .28, h)
        colors = ('#eeebfa', '#fefefe', '#ffffff', '#fcfcfe') if light else (
            '#321b4b', '#201032', '#20102f', '#29153e')
        for stop, color in zip((0, .13, .52, 1), colors):
            paper.setColorAt(stop, G.QColor(color))
        painter.fillRect(r, paper)
        _glow(painter, C.QPointF(w * .85, -22), w * .26, '#d4c8f2' if light else '#8345cd', 94 if light else 88)
        _glow(painter, C.QPointF(w * .63, -32), w * .18, '#fff0e3' if light else '#bc69fa', 105 if light else 45)
        light_library = light and not rail
        if light_library:
            _glow(painter, C.QPointF(w * .86, 0), w * .31, '#bda2ee', 102)
            _glow(painter, C.QPointF(w * .10, h * 1.02), w * .44, '#d7c3f5', 116)
        if not light or light_library:
            beam = G.QPainterPath(C.QPointF(w * .72, h * .12))
            beam.cubicTo(w * .79, h * .015, w * .91, h * .02, w * .96, -h * .07)
            violet = G.QLinearGradient(w * .72, 0, w * .96, 0)
            beam_color = G.QColor('#a77adf' if light else '#bf69ff')
            for stop, alpha in ((0, 0), (.61, 95 if light else 110), (1, 0)):
                beam_color.setAlpha(alpha)
                violet.setColorAt(stop, beam_color)
            for width in range(84, 0, -4):
                painter.setOpacity(.048 * exp(-.5 * (width / 34) ** 2))
                painter.setPen(G.QPen(G.QBrush(violet), width))
                painter.drawPath(beam)
            painter.setOpacity(1)

        if rail:
            self._render_rail(painter, rail, h, light)
        painter.restore()

        if not square:
            rim = G.QLinearGradient(0, 0, w, h * .44)
            colors = ('#ffffff', '#fff2ec', '#fdfcff', '#e8e4f6') if light else (
                '#865abb', '#ab65e7', '#623887', '#8e56cc')
            for stop, color in zip((0, .42, .69, 1), colors):
                rim.setColorAt(stop, G.QColor(color))
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            painter.setPen(G.QPen(G.QBrush(rim), 1.3))
            painter.drawPath(shape)

    @staticmethod
    def _render_rail(painter, rail, h, light):
        painter.save()
        painter.setClipRect(C.QRectF(0, 0, rail + 1, h), C.Qt.ClipOperation.IntersectClip)
        frost = G.QLinearGradient(0, 0, rail * .43, h)
        colors = ('#eeedf8', '#e7e5f7', '#eeedf9', '#dddaf6') if light else (
            '#3b2353', '#38204d', '#301a47', '#3b235b')
        for stop, color in zip((0, .44, .75, 1), colors):
            frost.setColorAt(stop, G.QColor(color))
        painter.fillRect(C.QRectF(0, 0, rail + 1, h), frost)
        _glow(painter, C.QPointF(rail * 1.06, h * .30), rail * .85,
              '#fffaff' if light else '#bd6bff', 222 if light else 50)
        _glow(painter, C.QPointF(rail * .12, h * .73), rail * .7,
              '#c2bbea' if light else '#8747d2', 163 if light else 104)
        _glow(painter, C.QPointF(rail * .40, h * .53), rail * .9,
              '#faf7ff' if light else '#573076', 143 if light else 115)
        _glow(painter, C.QPointF(rail * .89, h * .97), rail * .78,
              '#d8d5fa' if light else '#1c102e', 183 if light else 160)

        # Broad, soft reflection under a narrow, brighter edge, clipped by the pane.
        curves = (
            ((-.18, 1.20), (.24, .93), (.84, .89), (.94, .74), (1.11, .58), (.61, .38), (.03, .27)),
            ((-.16, .64), (.12, .56), (.69, .57), (.84, .48), (1.13, .34), (.66, .22), (.42, .12)),
        )
        for index, points in enumerate(curves):
            start, *control = [C.QPointF(x * rail, y * h) for x, y in points]
            ribbon = G.QPainterPath(start)
            ribbon.cubicTo(*control[:3])
            ribbon.cubicTo(*control[3:])
            reflection = G.QLinearGradient(0, 0, rail, h * .75)
            tints = ('#c7b1ee', '#a97de1', '#8958d0') if light else ('#9973e1', '#bb70ff', '#e3b1ff')
            for stop, color, alpha in zip((0, .45, 1), tints, (0, 84, 150) if light else (0, 32, 132)):
                tint = G.QColor(color)
                tint.setAlpha(alpha)
                reflection.setColorAt(stop, tint)
            for width in range(67, 1, -3):
                opacity = .132 * exp(-.5 * (width / 27) ** 2)
                painter.setOpacity(opacity * (1 if index == 0 else (.63 if light else .42)))
                painter.setPen(G.QPen(G.QBrush(reflection), width, C.Qt.PenStyle.SolidLine,
                                      C.Qt.PenCapStyle.RoundCap))
                painter.drawPath(ribbon)
        painter.setOpacity(1)
        boundary = G.QLinearGradient(0, 0, 0, h)
        for stop, alpha in ((0, 0), (.17, 200), (.81, 110), (1, 0)):
            tint = G.QColor('#ffffff' if light else '#a46cda')
            tint.setAlpha(alpha if light else alpha // 3)
            boundary.setColorAt(stop, tint)
        painter.fillRect(C.QRectF(rail - 1, 0, 1.3, h), boundary)
        painter.restore()

    def _render_feature(self, painter, rect, light):
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r = rect.adjusted(.85, .85, -.85, -.85)
        shape = G.QPainterPath()
        shape.addRoundedRect(r, 14, 14)
        shade = G.QLinearGradient(r.topLeft(), r.bottomRight())
        colors = ('#f8f7fd', '#f2f1fa', '#ebe9f8') if light else ('#48266b', '#301744', '#32194c')
        for stop, color in zip((0, .49, 1), colors):
            shade.setColorAt(stop, G.QColor(color))
        painter.fillPath(shape, shade)
        painter.save()
        painter.setClipPath(shape)
        light_library_header = light and self.surface == 'libraryHeader'
        _glow(painter, C.QPointF(r.width() * .23, -r.height() * .14), r.height() * 3.4,
              '#ddc8fa' if light_library_header else '#ffffff' if light else '#a459f4', 136 if light else 72)
        _glow(painter, C.QPointF(r.width() * .95, r.height() * 1.1), r.height() * 2.8,
              '#d4bef4' if light_library_header else '#dbd8f6' if light else '#9c4ff7',
              103 if light_library_header else 58 if light else 63)
        painter.restore()
        edge = G.QLinearGradient(0, 0, r.width() * .31, r.height())
        colors = ('#ffffff', '#f6f3fd', '#e4e0f3') if light else ('#c386ff', '#9555dd', '#8646ca')
        for stop, color in zip((0, .35, 1), colors):
            edge.setColorAt(stop, G.QColor(color))
        painter.setBrush(C.Qt.BrushStyle.NoBrush)
        painter.setPen(G.QPen(G.QBrush(edge), 1.2 if light else 1.5))
        painter.drawPath(shape)

    def _render(self, painter, rect, light):
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        r = rect.adjusted(.65, .65, -.65, -.65)
        if r.isEmpty():
            return
        w, h = r.width(), r.height()
        radius = 23 if self.surface == 'popup' else 17
        shape = G.QPainterPath()
        shape.addRoundedRect(r, radius, radius)

        sheen = G.QLinearGradient(r.topLeft(), r.bottomRight())
        colors = ('#fdfaff', '#eee8fc', '#f8f6ff') if light else ('#3b2354', '#28173d', '#301b47')
        for stop, color in zip((0, .54, 1), colors):
            tint = G.QColor(color)
            if self.surface == 'popup':
                tint.setAlpha(226 if light else 237)
            sheen.setColorAt(stop, tint)
        painter.fillPath(shape, sheen)
        painter.save()
        painter.setClipPath(shape)
        _glow(painter, C.QPointF(w * .86, h * .02), max(w * .9, 48),
              '#ffffff' if light else '#a46bf2', 210 if light else 90)
        _glow(painter, C.QPointF(w * .1, h * .91), max(w * .75, 43),
              '#bfa5fd' if light else '#8452d5', 95 if light else 56)

        if self.surface in ('rail', 'popup'):
            # A broad reflection softened into the panel, with a much fainter inner edge.
            refraction = G.QPainterPath()
            refraction.moveTo(-w * .25, h * .82)
            refraction.cubicTo(w * .38, h * .90, w * .78, h * .78, w * 1.24, h * .58)
            reflect = G.QLinearGradient(0, h * .70, w, h * .86)
            reflect.setColorAt(0, G.QColor(255, 255, 255, 0))
            reflect.setColorAt(.55, G.QColor(255, 255, 255, 146 if light else 30))
            reflect.setColorAt(1, G.QColor(255, 255, 255, 0))
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            for width, opacity in ((18, .16), (8, .26), (1.7, .76)):
                painter.setOpacity(opacity)
                painter.setPen(G.QPen(G.QBrush(reflect), width))
                painter.drawPath(refraction)
            painter.setOpacity(1)
        painter.restore()

        edge = G.QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, G.QColor('#ffffff' if light else '#aa7de3'))
        edge.setColorAt(.49, G.QColor('#dfd2f3' if light else '#624485'))
        edge.setColorAt(1, G.QColor('#ccbce6' if light else '#855cb0'))
        painter.setBrush(C.Qt.BrushStyle.NoBrush)
        painter.setPen(G.QPen(G.QBrush(edge), 1.05))
        painter.drawPath(shape)


class ResizeHandle(W.QWidget):
    def __init__(self, owner, edges, cursor):
        super().__init__(owner)
        self.edges = edges
        self.setCursor(cursor)
        self.hide()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            if self.window().windowHandle().startSystemResize(self.edges):
                event.accept()
                return
        super().mousePressEvent(event)


class GlassWindow(W.QWidget):
    """Top-level canvas with a custom caption and native system move/resize."""

    _sizing_left = False

    def nativeEvent(self, event_type, message):
        if event_type == b'windows_generic_MSG':
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0214:  # WM_SIZING: left, top-left, bottom-left
                self._sizing_left = msg.wParam in (1, 4, 7)
            elif self._sizing_left and msg.message == 0x0046 and msg.lParam:
                # WM_WINDOWPOSCHANGING: don't shift stale client pixels with the origin.
                pos = _WindowPos.from_address(msg.lParam)
                if not pos.flags & 0x0003:  # both moving and resizing
                    pos.flags |= 0x0100  # SWP_NOCOPYBITS
            elif self._sizing_left and msg.message == 0x0232:  # WM_EXITSIZEMOVE
                self._sizing_left = False
                self.update()
        return super().nativeEvent(event_type, message)

    def __init__(self, rail_width):
        super().__init__(None, C.Qt.WindowType.Window | C.Qt.WindowType.FramelessWindowHint
                         | C.Qt.WindowType.WindowSystemMenuHint | C.Qt.WindowType.WindowMinMaxButtonsHint
                         | C.Qt.WindowType.WindowCloseButtonHint)
        # Keep the native top-level surface opaque during Windows live resize.
        self.setAttribute(C.Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setCursor(C.Qt.CursorShape.ArrowCursor)
        self.artwork = GlassArtwork('window', rail_width)
        left, top, right, bottom = (C.Qt.Edge.LeftEdge, C.Qt.Edge.TopEdge,
                                    C.Qt.Edge.RightEdge, C.Qt.Edge.BottomEdge)
        self._resize_handles = [
            ResizeHandle(self, edges, cursor)
            for edges, cursor in (
                (left, C.Qt.CursorShape.SizeHorCursor),
                (top, C.Qt.CursorShape.SizeVerCursor),
                (right, C.Qt.CursorShape.SizeHorCursor),
                (bottom, C.Qt.CursorShape.SizeVerCursor),
                (left | top, C.Qt.CursorShape.SizeFDiagCursor),
                (right | top, C.Qt.CursorShape.SizeBDiagCursor),
                (left | bottom, C.Qt.CursorShape.SizeBDiagCursor),
                (right | bottom, C.Qt.CursorShape.SizeFDiagCursor),
            )
        ]

    def showEvent(self, event):
        super().showEvent(event)
        if G.QGuiApplication.platformName() == 'windows':
            # DWM clips the corners on supported versions of Windows without
            # requiring a per-pixel alpha surface.
            attribute = 33  # DWMWA_WINDOW_CORNER_PREFERENCE
            preference = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(self.winId())), attribute,
                ctypes.byref(preference), ctypes.sizeof(preference))

    def paintEvent(self, event):
        painter = G.QPainter(self)
        light = is_light()
        painter.fillRect(event.rect(), G.QColor('#fcfcfe' if light else '#20102f'))
        art = self.artwork
        if (self._sizing_left and art.layer is not None
                and art.key[1:] == (self.devicePixelRatioF(), light, True)):
            # Scale only the background, keeping the navigation rail at fixed width.
            old = art.key[0]
            rail = min(art.rail_width, old.width(), self.width())
            for x, width, source_width in ((0, rail, rail),
                                           (rail, self.width() - rail, old.width() - rail)):
                if width and source_width:
                    dpr = art.layer.devicePixelRatioF()
                    painter.drawPixmap(C.QRectF(x, 0, width, self.height()), art.layer,
                                       C.QRectF(x * dpr, 0, source_width * dpr, old.height() * dpr))
        else:
            art.draw(self, painter, light, square=True)
        painter.end()

    def hideEvent(self, event):
        self._sizing_left = False
        self.artwork.key = self.artwork.layer = None
        super().hideEvent(event)

    def _layout_resize_handles(self):
        w, h = self.width(), self.height()
        side, top, bottom = 7, 6, 7
        inner_width = max(0, w - 2 * side)
        inner_height = max(0, h - top - bottom)
        geometries = (
            (0, top, side, inner_height), (side, 0, inner_width, top),
            (w - side, top, side, inner_height), (side, h - bottom, inner_width, bottom),
            (0, 0, side, top), (w - side, 0, side, top),
            (0, h - bottom, side, bottom), (w - side, h - bottom, side, bottom),
        )
        visible = not self.isMaximized() and not self.isFullScreen()
        for handle, geometry in zip(self._resize_handles, geometries):
            handle.setGeometry(*geometry)
            handle.setVisible(visible)
            if visible:
                handle.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_resize_handles()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == C.QEvent.Type.WindowStateChange:
            self._layout_resize_handles()


class WindowCaption(W.QWidget):
    def __init__(self, owner, *, outer_margins):
        super().__init__(owner)
        top_inset = max(0, 10 - outer_margins.top())
        right_inset = max(0, 15 - outer_margins.right())
        self.setFixedHeight(31 + top_inset)
        self.owner = owner
        row = W.QHBoxLayout(self)
        row.setContentsMargins(0, top_inset, right_inset, 0)
        row.setSpacing(5)
        row.addStretch()
        self.buttons = {}
        for kind, title, action in (
                ('minimize', 'Свернуть', owner.showMinimized),
                ('maximize', 'Развернуть', self.toggle_maximized),
                ('close', 'Закрыть', owner.close)):
            button = W.QToolButton()
            button.setObjectName('captionButton')
            button.setProperty('captionAction', kind)
            button.setAccessibleName(title)
            button.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
            button.setFixedSize(51, 30)
            button.setIconSize(C.QSize(23, 23))
            button.clicked.connect(action)
            row.addWidget(button)
            self.buttons[kind] = button
        owner.installEventFilter(self)
        self.refresh()

    def refresh(self):
        for kind, button in self.buttons.items():
            glyph = 'restore' if kind == 'maximize' and self.owner.isMaximized() else kind
            button.setIcon(icon(glyph, '#20212d' if is_light() else '#eadef9', 23))
            if kind == 'maximize':
                button.setAccessibleName('Восстановить размер' if glyph == 'restore' else 'Развернуть')

    def eventFilter(self, obj, event):
        if obj is self.owner and event.type() in (C.QEvent.Type.WindowStateChange, C.QEvent.Type.PaletteChange):
            self.refresh()
        return super().eventFilter(obj, event)

    def toggle_maximized(self):
        if self.owner.isMaximized():
            self.owner.showNormal()
        else:
            self.owner.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton and self.owner.windowHandle().startSystemMove():
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class GlassFrame(W.QFrame):
    def __init__(self, surface='control', parent=None):
        super().__init__(parent)
        self.artwork = GlassArtwork(surface)
        self._reflection = 0.0
        self._reflection_animation = C.QVariantAnimation(self)
        self._reflection_animation.setDuration(190)
        self._reflection_animation.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        self._reflection_animation.valueChanged.connect(self._set_reflection)

    def _set_reflection(self, value):
        self._reflection = value
        self.update()

    def _animate_reflection(self, target):
        self._reflection_animation.stop()
        self._reflection_animation.setStartValue(self._reflection)
        self._reflection_animation.setEndValue(target)
        self._reflection_animation.start()

    def enterEvent(self, event):
        self._animate_reflection(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate_reflection(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = G.QPainter(self)
        light = is_light()
        self.artwork.draw(self, painter, light)
        if self._reflection > 0:
            path = G.QPainterPath()
            path.addRoundedRect(C.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 16, 16)
            painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
            painter.setClipPath(path)
            light_library_header = light and self.artwork.surface == 'libraryHeader'
            color = '#b995ef' if light_library_header else '#ffffff' if light else '#b77dff'
            strength = 115 if light_library_header else 85 if light else 48
            _glow(painter, C.QPointF(self.width() * .75, 0), max(75, self.width() * .62),
                  color, round(self._reflection * strength))
        painter.end()


def icon(kind, color='#30263e', size=20, *, fitted=False):
    """Render the matching outline icons and ClipTool's circular mark at high DPI."""
    pixmap = G.QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    if fitted:
        # Match the visible silhouette, accounting for the different glyph proportions.
        bounds = {
            'replay': (3.4, 3.2, 17.7, 18.2),
            'record': (1.7, 5.2, 20.1, 13.6),
            'sound': (2.2, 3.7, 20.6, 16.6),
            'bell': (4.2, 3.7, 15.6, 17.2),
            'keys': (1.7, 5.2, 20.6, 13.6),
            'settings': (1.1, 1.1, 21.8, 21.8),
        }
        x, y, w, h = bounds[kind]
        factor = 20 / max(w, h)
        painter.translate(12, 12)
        painter.scale(factor, factor)
        painter.translate(-x - w / 2, -y - h / 2)
    painter.setBrush(C.Qt.BrushStyle.NoBrush)
    painter.setPen(G.QPen(G.QColor(color), 1.65, C.Qt.PenStyle.SolidLine,
                          C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin))

    def line(*points):
        painter.drawPolyline([C.QPointF(x, y) for x, y in points])

    if kind == 'brand':
        light = is_light()
        shade = G.QLinearGradient(4, 3, 21, 22)
        shade.setColorAt(0, G.QColor('#ffffff' if light else '#2b2631'))
        shade.setColorAt(1, G.QColor('#f2eef9' if light else '#100e15'))
        painter.setPen(G.QPen(G.QColor('#dcd6ea' if light else '#55475f'), .65))
        painter.setBrush(shade)
        painter.drawEllipse(C.QRectF(1, 1, 22, 22))
        painter.setPen(C.Qt.PenStyle.NoPen)
        accent = G.QLinearGradient(8, 7, 17, 18)
        accent.setColorAt(0, G.QColor('#c4a0ff'))
        accent.setColorAt(1, G.QColor('#8255e7'))
        painter.setBrush(accent)
        painter.drawEllipse(C.QRectF(6.6, 6.6, 10.8, 10.8))
    elif kind == 'replay':
        painter.drawArc(C.QRectF(3.75, 4, 16.5, 16.5), 152 * 16, -306 * 16)
        line((4.7, 4.8), (4.7, 8.5), (8.5, 8.5))
        line((12, 8.5), (12, 12.5), (15, 14.2))
    elif kind == 'record':
        painter.drawRoundedRect(C.QRectF(2.5, 6, 12.5, 12), 2, 2)
        line((15, 10), (21, 7), (21, 17), (15, 14))
    elif kind == 'sound':
        line((3, 9), (7, 9), (12, 4.5), (12, 19.5), (7, 15), (3, 15), (3, 9))
        painter.drawArc(C.QRectF(10, 7.5, 8, 9), -60 * 16, 120 * 16)
        painter.drawArc(C.QRectF(7, 4.5, 15, 15), -51 * 16, 102 * 16)
    elif kind == 'bell':
        bell = G.QPainterPath(C.QPointF(5, 16))
        bell.cubicTo(7, 14, 6.5, 12, 7, 9)
        bell.cubicTo(7.5, 3, 16.5, 3, 17, 9)
        bell.cubicTo(17.5, 12, 17, 14, 19, 16)
        bell.closeSubpath()
        painter.drawPath(bell)
        painter.drawArc(C.QRectF(9, 16, 6, 4), 170 * 16, 200 * 16)
    elif kind == 'keys':
        painter.drawRoundedRect(C.QRectF(2.5, 6, 19, 12), 2, 2)
        for x in (6, 10, 14, 18):
            line((x, 10), (x + .4, 10))
        line((8, 14), (16, 14))
    elif kind == 'settings':
        points = []
        for tooth in range(8):
            for step, radius in enumerate((8.1, 10.1, 10.1, 8.1)):
                angle = (tooth + (.04, .20, .52, .69)[step]) * tau / 8
                points.append(C.QPointF(12 + cos(angle) * radius, 12 + sin(angle) * radius))
        painter.drawPolygon(points)
        painter.drawEllipse(C.QPointF(12, 12), 3.1, 3.1)
    elif kind == 'library':
        painter.drawRoundedRect(C.QRectF(3, 4, 18, 16), 2.5, 2.5)
        for x in (7.5, 16.5):
            line((x, 4), (x, 20))
        for y in (9, 15):
            line((3, y), (7.5, y))
            line((16.5, y), (21, y))
    elif kind == 'exit':
        line((11, 4), (5, 4), (5, 20), (11, 20))
        line((9.5, 12), (21, 12))
        line((17, 8), (21, 12), (17, 16))
    elif kind == 'monitor':
        painter.drawRoundedRect(C.QRectF(1.3, 4, 21.4, 13.7), 1.6, 1.6)
        line((12, 18), (12, 21))
        line((8, 21), (16, 21))
    elif kind == 'minimize':
        line((6, 12), (18, 12))
    elif kind == 'maximize':
        painter.drawRoundedRect(C.QRectF(6, 6, 12, 12), .6, .6)
    elif kind == 'restore':
        line((9, 8), (9, 5), (19, 5), (19, 15), (16, 15))
        painter.drawRect(C.QRectF(5.5, 8.5, 10.5, 10.5))
    elif kind == 'close':
        line((6, 6), (18, 18))
        line((18, 6), (6, 18))
    elif kind == 'chevron':
        line((9, 5), (16, 12), (9, 19))
    painter.end()
    return G.QIcon(pixmap)


class BrandMark(W.QLabel):
    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self._light = None
        self.refresh()

    def refresh(self):
        light = is_light()
        if self._light == light:
            return
        self._light = light
        size = self.width()
        self.setPixmap(icon('brand', size=size).pixmap(size, size))

def style(theme):
    """Style the existing controls around the painted glass, with identical geometry in both themes."""
    light = theme == 'light'
    ink = '#241a33' if light else '#fff4ff'
    muted = '#726583' if light else '#cbb4db'
    accent = '#7541d1' if light else '#d2aaff'
    surface = '#fcfaff' if light else '#2c1a40'
    inset = '#f6f1fc' if light else '#241335'
    edge = '#e4d8f6' if light else '#573577'
    divider = '#ece4f6' if light else '#48305e'
    hover = '#eee3fc' if light else '#45305d'
    selected = '#e9dcff' if light else '#543476'
    hot_edge = '#ceb5ff' if light else '#9465ce'
    base = '#fcfaff' if light else '#1c102c'
    primary = '#8255e7'
    primary_hover = '#925dec' if light else '#a16cff'
    danger = '#a53658' if light else '#ffb2c7'
    main_ink = '#171925' if light else '#faf0ff'
    quiet_ink = '#676678' if light else '#cdb6e2'
    rail_hover = 'rgba(255,255,255,115)' if light else 'rgba(165,105,227,29)'
    rail_selected = ('stop:0 rgba(248,246,255,203),stop:.52 rgba(224,215,253,216),stop:1 rgba(233,219,251,190)'
                     if light else 'stop:0 #51306f,stop:.57 #492964,stop:1 #603a82')
    rail_edge = '#ffffff' if light else '#8654ae'
    button_edge = '#b7b7c8' if light else '#9c64cc'
    row_divider = '#e0e0e8' if light else '#53366b'
    row_surface = 'transparent' if light else 'rgba(127,75,155,40)'
    row_edge = 'transparent' if light else '#442758'
    row_hover = 'rgba(124,76,220,16)' if light else 'rgba(188,128,255,29)'
    row_focus = '#9b74e8' if light else '#ad76f1'
    locked_surface = '#efedf2' if light else '#32283e'
    disabled_ink = '#9291a1' if light else '#9d8eac'
    return f"""
QWidget {{color:{ink};font-weight:400;}}
QWidget#main,QWidget#library {{background:transparent;}}
QScrollArea,QScrollArea>QWidget>QWidget {{background:transparent;}}
QWidget#settingsPage,QWidget#mainContent,QWidget#sidebar {{background:transparent;}}
QFrame#sidebar,QFrame#replayCard,QFrame#libraryHeader,QFrame#libraryTransport,
QWidget#quickPanel QFrame#quickTopCard {{background:transparent;border:0;}}
QLabel#pageTitle {{font-size:36px;font-weight:700;color:{main_ink};}}
QLabel#libraryPageTitle {{font-size:24px;font-weight:700;color:{ink};}}
QLabel[themeRole="brand"],QLabel[themeRole="quickBrand"] {{font-size:22px;font-weight:700;color:{ink};}}
QWidget#sidebar QLabel[themeRole="brand"] {{font-size:27px;color:{main_ink};}}
QLabel[themeRole="muted"] {{color:{muted};font-size:15px;font-weight:400;}}
QLabel[themeRole="libraryTitle"] {{font-size:18px;font-weight:600;color:{ink};}}
QLabel[themeRole="value"] {{color:{accent};font-weight:600;}}
QLabel#replayState {{font-size:23px;font-weight:600;color:{main_ink};}}
QCheckBox#replayToggle[hero="true"]::indicator,
QCheckBox#replayToggle[hero="true"]::indicator:checked {{width:76px;height:40px;image:none;background:transparent;border:0;}}
QToolButton#captionButton {{background:transparent;border:1px solid transparent;border-radius:8px;padding:0;min-height:28px;max-height:28px;}}
QToolButton#captionButton:hover,QToolButton#captionButton:pressed {{
    background:{'rgba(36,31,45,13)' if light else 'rgba(255,255,255,24)'};
}}
QToolButton#captionButton[captionAction="close"]:hover {{background:{'#f9e1eb' if light else '#59314f'};}}

QMenu#monitorPickerMenu QCheckBox#monitorCheck {{
    font-family:'@UI_FONT@';font-size:19px;font-weight:400;color:{main_ink};
}}
QPushButton#navButton {{
    color:{main_ink};font-size:19px;font-weight:400;text-align:left;background:transparent;
    border:1px solid transparent;border-radius:14px;padding:0 19px;min-height:53px;max-height:53px;
}}
QPushButton#navButton:hover {{background:{rail_hover};}}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {{
    color:{main_ink};background:qlineargradient(x1:0,y1:0,x2:.81,y2:1,{rail_selected});
    font-weight:600;border:1px solid {rail_edge};
}}
QPushButton#navButton:focus {{border-color:{row_focus};}}
QPushButton#ghostButton {{
    background:{surface};color:{ink};border:1px solid {hot_edge};border-radius:10px;font-weight:600;
}}
QPushButton#ghostButton:hover {{background:{hover};border-color:{accent};}}
QWidget#main QPushButton#openLibraryButton {{
    background:{'rgba(255,255,255,155)' if light else 'rgba(121,66,156,53)'};color:{main_ink};
    border:1px solid {button_edge};border-radius:11px;font-size:18px;font-weight:600;padding:0 14px;min-height:43px;max-height:43px;
}}
QWidget#main QPushButton#openLibraryButton:hover,QWidget#main QPushButton#openLibraryButton:focus {{
    background:{row_hover};border-color:{row_focus};
}}
QGroupBox {{background:{surface};border:1px solid {edge};border-radius:15px;}}
QGroupBox::title {{color:{muted};font-weight:600;}}
QWidget#main QGroupBox[settingsRows="false"] {{
    background:{row_surface};border-color:{row_divider};border-radius:13px;margin:26px 1px 1px;
    color:{main_ink};font-size:17px;font-weight:600;
}}
QWidget#main QGroupBox[settingsRows="false"]::title {{color:{main_ink};font-size:18px;font-weight:600;}}
QWidget#main QGroupBox[settingsRows="false"] QLabel[rowLabel="true"] {{color:{main_ink};font-size:19px;font-weight:600;}}
QWidget#main QGroupBox[settingsRows="false"] QComboBox,
QWidget#main QGroupBox[settingsRows="false"] QLineEdit,
QWidget#main QPushButton#assignHotkey {{
    background:transparent;color:{main_ink};border:1px solid {row_divider};border-radius:9px;
    font-size:19px;font-weight:400;padding:0 32px 0 9px;min-height:34px;
}}
QWidget#main QGroupBox[settingsRows="false"] QLineEdit {{padding:0 9px;}}
QWidget#main QGroupBox[settingsRows="false"] QComboBox:hover,
QWidget#main QGroupBox[settingsRows="false"] QLineEdit:hover,
QWidget#main QPushButton#assignHotkey:hover {{background:{row_hover};}}
QWidget#main QGroupBox[settingsRows="false"] QComboBox:focus,
QWidget#main QGroupBox[settingsRows="false"] QLineEdit:focus {{border-color:{row_focus};}}
QWidget#main QGroupBox[settingsRows="false"] QPushButton {{font-size:16px;}}
QWidget#main QGroupBox[settingsRows="false"] QPushButton#assignHotkey {{font-size:19px;font-weight:400;}}
QWidget#main QPushButton[recordAction] {{font-size:18px;font-weight:600;}}
QWidget#main QGroupBox[settingsRows="false"] QLineEdit {{font-size:17px;}}
QWidget#main QLabel[themeRole="value"] {{color:{main_ink};font-size:19px;font-weight:400;}}
QComboBox QAbstractItemView {{font-size:18px;font-weight:400;}}
QWidget#main QGroupBox#indicatorSettingsBox[locked="true"] {{background:{locked_surface};}}
QFrame#libraryHeaderDivider {{background:{divider};border:0;}}
QGroupBox[settingsRows="true"] {{background:{row_surface};border:1px solid {row_edge};border-radius:14px;margin:1px;padding:0;}}
QGroupBox[settingsRows="true"] QLabel[rowLabel="true"] {{font-size:19px;font-weight:600;color:{main_ink};}}
QGroupBox[settingsRows="true"] QComboBox,
QGroupBox[settingsRows="true"] QPushButton#monitorPickerButton {{
    background:transparent;color:{main_ink};border:1px solid transparent;border-radius:9px;
    font-size:19px;font-weight:400;min-height:45px;max-height:45px;padding:0 32px 0 9px;
}}
QGroupBox[settingsRows="true"] QPushButton#monitorPickerButton {{padding-left:88px;min-height:45px;max-height:45px;}}
QGroupBox[settingsRows="true"] QLineEdit {{font-size:19px;font-weight:400;color:{main_ink};}}
QGroupBox[settingsRows="true"] QComboBox:hover,
QGroupBox[settingsRows="true"] QPushButton#monitorPickerButton:hover {{background:{row_hover};}}
QGroupBox[settingsRows="true"] QPushButton#monitorPickerButton:focus {{border-color:{row_focus};background:{row_hover};}}
QWidget#main QGroupBox#recordSettingsBox[settingsRows="true"][locked="true"] {{
    background:{locked_surface};border:1px solid transparent;
}}
QWidget#main QGroupBox#recordSettingsBox[settingsRows="true"][locked="true"] QLabel[rowLabel="true"],
QGroupBox[settingsRows="true"] QPushButton#monitorPickerButton:disabled,
QGroupBox[settingsRows="true"] QComboBox:disabled {{color:{disabled_ink};background:transparent;border-color:transparent;}}
QWidget#main QGroupBox#recordSettingsBox[settingsRows="true"][locked="true"] QComboBox:disabled,
QWidget#main QGroupBox#recordSettingsBox[settingsRows="true"][locked="true"] QPushButton#monitorPickerButton:disabled {{
    color:{disabled_ink};background:transparent;border-color:transparent;
}}
QGroupBox#clipOptionsPanel QWidget#settingCheckRow {{min-height:49px;max-height:49px;}}
QGroupBox#clipOptionsPanel QSpinBox {{
    background:transparent;color:{main_ink};border:1px solid transparent;border-radius:9px;
    font-size:19px;font-weight:400;min-height:45px;max-height:45px;padding:0 29px 0 9px;
}}
QGroupBox#clipOptionsPanel QSpinBox:hover {{background:{row_hover};}}
QGroupBox#clipOptionsPanel QSpinBox:focus {{border-color:{row_focus};}}
QScrollArea#settingsScroll QScrollBar[accentScroll="true"]:vertical {{width:14px;}}
QScrollArea#settingsScroll QScrollBar[accentScroll="true"]::handle:vertical {{margin:0 3px;}}
QWidget#quickPanel QFrame#quickAudioCard,QWidget#quickPanel QTabWidget::pane {{
    background:{surface};border:1px solid {edge};border-radius:15px;
}}
QWidget#library QFrame#libraryInfoCard,QWidget#library QFrame#libraryListCard {{
    background:transparent;border:0;border-right:1px solid {row_divider};border-radius:0;
}}
QWidget#library QFrame#libraryEditorCard {{background:transparent;border:0;}}
QWidget#library QGroupBox {{background:{'rgba(249,249,254,179)' if light else '#2a193e'};border-color:{row_divider};}}
QWidget#videoHostCard {{background:#100a18;border:1px solid {edge};border-radius:16px;}}
QWidget#library QLabel#libraryPageTitle {{color:{main_ink};font-size:26px;}}
QWidget#library QLabel[themeRole="libraryTitle"] {{color:{main_ink};font-size:19px;font-weight:600;}}
QWidget#library QLabel[themeRole="sectionLabel"] {{color:{quiet_ink};font-size:16px;font-weight:600;}}
QWidget#library QLineEdit,QWidget#library QComboBox,
QWidget#library QLabel[themeRole="readingValue"] {{color:{main_ink};font-size:16px;font-weight:400;}}
QSplitter::handle {{background:transparent;width:8px;}}
QListWidget[libraryList="true"] {{background:transparent;border:0;}}
QListWidget#libraryFolders {{color:{main_ink};font-size:16px;font-weight:400;}}
QListWidget[libraryList="true"]::item {{color:{ink};border-radius:9px;border:1px solid transparent;}}
QListWidget[libraryList="true"]::item:hover {{background:{hover};color:{ink};}}
QListWidget[libraryList="true"]::item:selected,QListWidget[libraryList="true"]::item:selected:!active {{
    background:{selected};border:1px solid {hot_edge};color:{ink};
}}
QPushButton[libraryAction="true"] {{color:{ink};background:{surface};border:1px solid {edge};border-radius:9px;min-height:22px;font-size:15px;font-weight:600;}}
QPushButton[libraryAction="true"]:hover {{background:{hover};border-color:{hot_edge};}}
QPushButton[libraryAction="true"][accent="true"]:enabled {{
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #9867f2,stop:1 #7741d3);
    color:white;border:1px solid #9c76ef;
}}
QPushButton[libraryAction="true"][accent="true"]:hover {{background:{primary_hover};}}
QPushButton[libraryAction="true"]:disabled {{color:{muted};background:transparent;border-color:{divider};}}
QWidget#quickPanel QTabBar::tab {{background:{inset};color:{ink};border:1px solid {edge};border-radius:10px;min-width:140px;padding:7px 9px;font-size:16px;font-weight:600;}}
QWidget#quickPanel QTabBar::tab:hover:!selected {{background:{hover};border-color:{hot_edge};}}
QWidget#quickPanel QTabBar::tab:selected {{
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,{'stop:0 #f2eafb,stop:1 #dbcbf7' if light else 'stop:0 #774ca4,stop:1 #623b8a'});
    color:{main_ink};border:1px solid {button_edge};
}}
QWidget#quickPanel QPushButton {{background:{inset};border:1px solid {edge};border-radius:9px;}}
QWidget#quickPanel QPushButton:hover {{background:{hover};border-color:{hot_edge};}}
QWidget#quickPanel QTabWidget::pane {{background:transparent;border:0;}}
QWidget#quickPanel QGroupBox[quickSettings="true"] {{
    background:transparent;border:1px solid transparent;border-radius:12px;margin:0;padding:0;
}}
QWidget#quickPanel QLabel[rowLabel="true"] {{color:{main_ink};font-size:16px;font-weight:600;}}
QWidget#quickPanel QLabel[themeRole="value"] {{color:{main_ink};font-size:16px;font-weight:400;}}
QWidget#quickPanel QGroupBox[quickSettings="true"] QComboBox,
QWidget#quickPanel QGroupBox[quickSettings="true"] QPushButton#monitorPickerButton {{
    background:transparent;border:1px solid transparent;color:{main_ink};border-radius:8px;
    font-size:16px;font-weight:400;padding:0 31px 0 8px;min-height:26px;max-height:26px;
}}
QWidget#quickPanel QGroupBox[quickSettings="true"] QLineEdit {{font-size:16px;font-weight:400;color:{main_ink};}}
QWidget#quickPanel QGroupBox[quickSettings="true"] QComboBox:hover,
QWidget#quickPanel QGroupBox[quickSettings="true"] QPushButton#monitorPickerButton:hover {{background:{row_hover};}}
QWidget#quickPanel QGroupBox[quickSettings="true"] QComboBox:focus,
QWidget#quickPanel QGroupBox[quickSettings="true"] QPushButton#monitorPickerButton:focus {{border-color:{row_focus};}}
QWidget#quickPanel QGroupBox#recordSettingsBox[quickSettings="true"][locked="true"] {{background:{locked_surface};border:1px solid {row_divider};}}
QWidget#quickPanel QGroupBox#recordSettingsBox[quickSettings="true"][locked="true"] QLabel[rowLabel="true"],
QWidget#quickPanel QGroupBox#recordSettingsBox[quickSettings="true"][locked="true"] QComboBox:disabled,
QWidget#quickPanel QGroupBox#recordSettingsBox[quickSettings="true"][locked="true"] QPushButton#monitorPickerButton:disabled {{
    background:transparent;border-color:transparent;color:{disabled_ink};
}}
QWidget#quickPanel QPushButton[accent="true"]:enabled {{background:{primary};color:white;border-color:{hot_edge};}}
QWidget#quickPanel QPushButton[accent="true"]:hover {{background:{primary_hover};}}
QWidget#quickPanel QPushButton[quickAction="true"] {{
    font-family:'@UI_FONT@';font-size:15px;font-weight:600;min-height:26px;max-height:26px;padding:0 3px;color:{main_ink};
}}
QWidget#quickPanel QPushButton#quitClipTool {{color:{danger};}}
QFrame#libraryUndo {{
    background:{'rgba(252,250,255,218)' if light else 'rgba(45,27,64,216)'};
    border:1px solid {button_edge};border-radius:11px;
}}
QLabel#libraryUndoTitle {{color:{main_ink};font-size:16px;font-weight:600;}}
QPushButton#libraryUndoAction {{
    background:transparent;border:1px solid transparent;color:{accent};border-radius:6px;
    font-size:15px;font-weight:600;padding:2px 6px;
}}
QPushButton#libraryUndoAction:hover {{background:{hover};border-color:{button_edge};}}
QProgressBar#libraryUndoProgress {{background:{edge};border:0;border-radius:1px;}}
QProgressBar#libraryUndoProgress::chunk {{background:{accent};border-radius:1px;}}
QFrame#clipDialog {{
    border:1px solid {edge};border-radius:19px;
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {surface},stop:1 {inset});
}}
QLabel#dialogTitle {{color:{main_ink};font-size:25px;font-weight:700;}}
QLabel#dialogBadge {{qproperty-alignment: AlignCenter;background:{hover};border-radius:10px;color:{accent};font-size:21px;font-weight:700;}}
QLabel#dialogBadge[warning="true"] {{
    background:{'#f9e1eb' if light else '#543049'};color:{danger};
}}
QLabel#dialogMessage {{qproperty-alignment: AlignLeft | AlignTop;font-size:18px;color:{main_ink};}}
QLabel#dialogDetail {{background:{row_hover};border:1px solid {edge};border-radius:9px;padding:8px 11px;font-size:17px;font-weight:600;}}
QMenu#monitorPickerMenu[compact="true"] {{padding:4px;}}
QFrame#infoCard {{background:{surface};border:1px solid {button_edge};border-radius:12px;}}
QLabel#infoCardText {{color:{main_ink};font-size:15px;}}
"""
