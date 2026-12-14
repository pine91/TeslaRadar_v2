"""Inspect a verified HDF5 run locally, without a market connection."""
import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QHeaderView, QHBoxLayout, QLabel,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .engine import Replay
from .storage import load_hdf


def money(cents):
    return f"{cents / 100:,.2f}"


class EquityChart(QWidget):
    def __init__(self, quotes, rules):
        super().__init__()
        replay = Replay(rules)
        self.values = [0]
        for q in quotes:
            replay.step(q)
            self.values.append(replay.equity - rules.cash)
        self.setFixedHeight(112)

    def paintEvent(self, event):
        low, high = min(self.values), max(self.values)
        width, height = self.width() - 124, self.height() - 26

        def y(value):
            return 13 + round((high - value) / max(high - low, 1) * height)

        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("#ffffff"))
            painter.setPen(QColor("#52687b"))
            painter.drawText(10, 18, "$" + money(high))
            if low != high:
                painter.drawText(10, height + 18, "$" + money(low))
            painter.setPen(QColor("#c2cdd7"))
            painter.drawLine(102, y(0), 102 + width, y(0))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#00796c"), 1.6))
            last = (102, y(0))
            for i, value in enumerate(self.values):
                point = (102 + round(i * width / (len(self.values) - 1)), y(value))
                painter.drawLine(*last, *point)
                last = point


def window(path: Path):
    quotes, session, record = load_hdf(path)
    if sys.platform == "win32":
        font_file = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "malgun.ttf"
        font_id = QFontDatabase.addApplicationFont(str(font_file))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            QApplication.setFont(QFont(families[0]))
    info = record["summary"]
    widget = QWidget()
    widget.setWindowTitle("TeslaRadar | Replay")
    widget.resize(860, 625)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(14)
    widget.setStyleSheet("""
        QWidget {background:#f5f8fb;color:#163650;font-size:14px}
        QLabel#heading {color:#006958;font-size:20px;font-weight:bold}
        QTableWidget {background:white;border:1px solid #d4e2eb;gridline-color:#ecf1f5}
        QHeaderView::section {background:#143650;color:white;padding:7px;border:0}
    """)
    heading = QLabel("TeslaRadar   /   모의 체결 기록")
    heading.setObjectName("heading")
    layout.addWidget(heading)
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(f'{record["source"]}   ·   호가 {len(quotes):,}건   ·   모의 체결 {len(session.fills):,}건')
    layout.addWidget(label)
    counters = QHBoxLayout()
    for title, value in [("평가손익", "$" + money(info["pnl_cents"])),
                         ("최대 낙폭", "$" + money(info["drawdown_cents"])),
                         ("수수료", "$" + money(session.fees)), ("기말 수량", str(session.position))]:
        tile = QLabel(f"{title}   <b>{value}</b>")
        tile.setStyleSheet("background:#e2eef3; padding:10px; border-radius:5px")
        counters.addWidget(tile)
    layout.addLayout(counters)
    layout.addWidget(QLabel("누적 평가손익 ($)  ·  호가 순서"))
    layout.addWidget(EquityChart(quotes, session.rules))
    fills = session.fills[-500:]
    table = QTableWidget(len(fills), 5)
    table.setHorizontalHeaderLabels(["호가 순번", "수량 변화", "체결가 ($)", "수수료 ($)", "호가 잔량"])
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for i, fill in enumerate(reversed(fills)):
        q = quotes[fill.seq - 1]
        depth = q.ask_size if fill.quantity > 0 else q.bid_size
        values = (str(fill.seq), f"{fill.quantity:+}", money(fill.price), money(fill.fee), str(depth))
        for j, value in enumerate(values):
            cell = QTableWidgetItem(value)
            cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(i, j, cell)
    layout.addWidget(table)
    layout.addWidget(QLabel("최근 500건까지 표시합니다. 기말 잔량은 마지막 매수호가로 평가합니다."))
    return widget


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    view = window(args.file)
    view.show()
    sys.exit(app.exec())
