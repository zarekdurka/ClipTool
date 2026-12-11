"""Short-lived launch artwork. The parent owns the write end of the startup pipe."""

import ctypes
import subprocess
import sys


def launch(script):
    command = [sys.executable]
    if not getattr(sys, 'frozen', False):
        command.append(script)
    try:
        return subprocess.Popen(
            [*command, '--startup-splash'], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except OSError:
        return None


def show_splash():
    from ctypes import wintypes

    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = wintypes.HANDLE
    pipe = wintypes.HANDLE(kernel.GetStdHandle(-10))

    def loading():
        return bool(kernel.PeekNamedPipe(pipe, None, 0, None, None, None))

    if not loading():
        return 0

    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

    class Splash(W.QWidget):
        def __init__(self):
            super().__init__(None, C.Qt.WindowType.SplashScreen | C.Qt.WindowType.FramelessWindowHint
                             | C.Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(C.Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setWindowTitle('Запуск ClipTool')
            self.setFixedSize(192, 192)
            self.clock = C.QElapsedTimer()
            self.clock.start()
            self.timer = C.QTimer(self)
            self.timer.setTimerType(C.Qt.TimerType.PreciseTimer)
            self.timer.timeout.connect(self.advance)
            self.timer.start(16)

        def advance(self):
            if loading():
                self.update()
            else:
                app.quit()

        def paintEvent(self, event):
            painter = G.QPainter(self)
            painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
            background = G.QLinearGradient(0, 0, 192, 0)
            background.setColorAt(0.4999, G.QColor('#8255e7'))
            background.setColorAt(0.5, G.QColor('#ffffff'))
            painter.setPen(C.Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(C.QRectF(0, 0, 192, 192), 18, 18)

            center = C.QPointF(96, 86)
            painter.setPen(G.QPen(G.QColor('#e4daf7'), 1))
            painter.setBrush(G.QColor('white'))
            painter.drawEllipse(center, 33, 33)
            ring = C.QRectF(69, 59, 54, 54)
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            painter.setPen(G.QPen(G.QColor('#e8dff9'), 3.2))
            painter.drawEllipse(ring)
            pen = G.QPen(G.QColor('#8255e7'), 3.2)
            pen.setCapStyle(C.Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            cycle_ns = 1_500_000_000
            phase = (self.clock.nsecsElapsed() % cycle_ns) / cycle_ns
            painter.drawArc(ring, round((90 - phase * 360) * 16), -68 * 16)
            painter.setPen(C.Qt.PenStyle.NoPen)
            painter.setBrush(G.QColor('#1e1a2b'))
            painter.drawEllipse(center, 18, 18)
            painter.setBrush(G.QColor('#8b5cf6'))
            painter.drawEllipse(center, 9.6, 9.6)

            caption = C.QRectF(48, 147, 96, 26)
            painter.setBrush(G.QColor(245, 240, 255, 231))
            painter.drawRoundedRect(caption, 13, 13)
            font = G.QFont('Segoe UI')
            font.setPixelSize(13)
            font.setWeight(G.QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(G.QColor('#38244e'))
            painter.drawText(caption, C.Qt.AlignmentFlag.AlignCenter, 'Запуск…')

    app = W.QApplication([sys.argv[0]])
    window = Splash()
    screen = app.screenAt(G.QCursor.pos()) or app.primaryScreen()
    window.move(screen.availableGeometry().center() - window.rect().center())
    if not loading():
        return 0
    window.show()
    return app.exec()
