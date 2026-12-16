# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""主窗口：顶栏 + 左侧步骤栏 + 右侧页面堆叠 + 底部状态栏。"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import CLIENT_VERSION, theme
from .state import Session
from .widgets import StepButton, label

STEPS = [
    ("导入板数据", "选择文件夹或文件，核对解析结果"),
    ("板布局 / 对照", "指定阳性 / 阴性 / 空白孔位"),
    ("化合物库配对", "读入库表，把检测板与库板对上"),
    ("分析规则", "命中方向、阈值与归一化方式"),
    ("运行与报告", "生成并打开交互式报告"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session = Session()
        self.setWindowTitle("高通量筛选 · 板数据分析（96 / 384 / 1536）")
        self.resize(1360, 900)
        self.setMinimumSize(1180, 760)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_appbar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        body.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        self.stack.setStyleSheet(f"background:{theme.BG};")
        body.addWidget(self.stack, 1)

        # 页面（延迟导入，避免循环依赖）
        from .pages.p1_import import ImportPage
        from .pages.p2_layout import LayoutPage
        from .pages.p3_library import LibraryPage
        from .pages.p4_rules import RulesPage
        from .pages.p5_run import RunPage

        self.page_import = ImportPage(self)
        self.page_layout = LayoutPage(self)
        self.page_library = LibraryPage(self)
        self.page_rules = RulesPage(self)
        self.page_run = RunPage(self)
        for pg in (self.page_import, self.page_layout, self.page_library,
                   self.page_rules, self.page_run):
            pg.changed.connect(self.on_page_changed)
            self.stack.addWidget(pg)

        self.status_label = QLabel("就绪")
        self._status_left = QLabel("")
        sb = self.statusBar()
        sb.addWidget(self._status_left, 1)
        sb.addPermanentWidget(self.status_label)
        sb.setSizeGripEnabled(True)

        self._build_menu()
        self.goto(0)
        self.refresh_steps()

    # ------------------------------------------------------------ 外观
    def _build_appbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("AppBar")
        bar.setFixedHeight(58)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(20, 0, 20, 0)
        lay.setSpacing(12)

        brand = label("HTS", "BrandMark")
        brand.setAlignment(Qt.AlignCenter)
        brand.setFixedSize(34, 34)
        lay.addWidget(brand)

        title = label("高通量筛选 · 板数据分析（96 / 384 / 1536）", "AppTitle")
        sub = label("桌面客户端 ｜ 计算内核 v4", "AppSub")
        box = QVBoxLayout()
        box.setSpacing(1)
        box.addWidget(title)
        box.addWidget(sub)
        lay.addLayout(box)
        lay.addSpacing(6)
        lay.addWidget(label(CLIENT_VERSION, "VersionChip"))
        lay.addStretch(1)

        self.btn_open_dir = QPushButton("打开输出目录")
        self.btn_open_dir.setProperty("variant", "ghost")
        self.btn_open_dir.clicked.connect(self.open_outdir)
        self.btn_open_dir.setEnabled(False)
        lay.addWidget(self.btn_open_dir)
        return bar

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("SideBar")
        side.setFixedWidth(248)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(6)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(4)
        cap_row.addWidget(label("分析流程", "SideCaption"))
        cap_row.addStretch(1)
        self.step_prog = label("", "Faint")
        self.step_prog.setStyleSheet(f"padding-right:4px;color:{theme.TEXT_FAINT};")
        cap_row.addWidget(self.step_prog)
        lay.addLayout(cap_row)
        lay.addSpacing(4)
        self.step_buttons = []
        for i, (title, hint) in enumerate(STEPS):
            b = StepButton(i, title)
            b.clicked.connect(self.goto)
            b.setToolTip(hint)
            lay.addWidget(b)
            self.step_buttons.append(b)
        lay.addStretch(1)

        # 当前会话摘要
        self.sess_box = QWidget()
        self.sess_box.setObjectName("Card")
        self.sess_box.setStyleSheet(
            f"#Card{{background:{theme.NEUTRAL_SOFT};"
            f"border:1px solid {theme.BORDER_STRONG};border-radius:8px;}}")
        sbl = QVBoxLayout(self.sess_box)
        sbl.setContentsMargins(12, 10, 12, 10)
        sbl.setSpacing(4)
        sbl.addWidget(label("当前会话", "SideCaption"))
        self.sess_text = QLabel("尚未导入数据")
        self.sess_text.setObjectName("Hint")
        self.sess_text.setWordWrap(True)
        sbl.addWidget(self.sess_text)
        lay.addWidget(self.sess_box)
        return side

    def _build_menu(self):
        m = self.menuBar()
        m.setStyleSheet(
            f"QMenuBar{{background:{theme.SURFACE};border-bottom:1px solid {theme.BORDER};}}"
            f"QMenuBar::item{{padding:6px 12px;background:transparent;border-radius:5px;}}"
            f"QMenuBar::item:selected{{background:{theme.ACCENT_SOFT};color:{theme.ACCENT_TEXT};}}")

        fm = m.addMenu("文件")
        act_open = QAction("导入板数据文件夹…", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(lambda: (self.goto(0),
                                            self.page_import.choose_folder()))
        fm.addAction(act_open)
        act_files = QAction("选择板数据文件…", self)
        act_files.triggered.connect(lambda: (self.goto(0),
                                             self.page_import.choose_files()))
        fm.addAction(act_files)
        fm.addSeparator()
        act_out = QAction("打开输出目录", self)
        act_out.triggered.connect(self.open_outdir)
        fm.addAction(act_out)
        fm.addSeparator()
        act_quit = QAction("退出", self)
        act_quit.setShortcut("Ctrl+Q")
        act_quit.triggered.connect(self.close)
        fm.addAction(act_quit)

        nm = m.addMenu("导航")
        for i, (title, _) in enumerate(STEPS):
            a = QAction(f"{i + 1}. {title}", self)
            a.setShortcut(f"Ctrl+{i + 1}")
            a.triggered.connect(lambda _=False, k=i: self.goto(k))
            nm.addAction(a)

        hm = m.addMenu("帮助")
        a_about = QAction("关于", self)
        a_about.triggered.connect(self.about)
        hm.addAction(a_about)

    # ------------------------------------------------------------ 导航
    def goto(self, index: int):
        if index < 0 or index >= self.stack.count():
            return
        # 未导入数据时，除第 1 页外都先拉回导入页
        if index > 0 and not self.session.plates:
            index = 0
            self.status_label.setText("请先导入板数据")
        self.stack.setCurrentIndex(index)
        page = self.stack.widget(index)
        if hasattr(page, "on_enter"):
            try:
                page.on_enter()
            except Exception as exc:  # noqa: BLE001
                print(f"[page.on_enter] {exc!r}")
        self.refresh_steps()

    def refresh_steps(self):
        cur = self.stack.currentIndex()
        done = self._done_steps()
        for i, b in enumerate(self.step_buttons):
            b.set_state("current" if i == cur else ("done" if i in done else "todo"))
        self.step_prog.setText(f"完成 {len(done)}/{len(self.step_buttons)}")

        s = self.session
        parts = []
        if s.plates:
            parts.append(f"{len(s.plates)} 块板")
        if s.lib is not None:
            parts.append(f"库 {len(s.lib):,} 条")
            if s.mapping:
                parts.append(f"配对 {len(s.mapping)}/{len(s.plate_ids)}")
        self.sess_text.setText("　·　".join(parts) if parts else "尚未导入数据")
        self.btn_open_dir.setEnabled(bool(s.outdir and os.path.isdir(s.outdir)))

    def _done_steps(self) -> set:
        s = self.session
        done = set()
        if s.plates:
            done.add(0)
            if s.layout_mode:
                try:
                    s.status_map()
                    done.add(1)
                except Exception:  # noqa: BLE001
                    pass
        if s.lib is not None:
            done.add(2)
        if s.hit_rule is not None:
            done.add(3)
        if s.result:
            done.add(4)
        return done

    def on_page_changed(self):
        self.refresh_steps()

    def set_status(self, text: str):
        self.status_label.setText(text)

    # ------------------------------------------------------------ 动作
    def open_outdir(self):
        outdir = self.session.outdir or (self.session.result or {}).get("outdir")
        if not outdir or not os.path.isdir(outdir):
            QMessageBox.information(self, "提示", "还没有生成输出目录。")
            return
        os.startfile(outdir)  # noqa: S606  (Windows 本地打开文件夹)

    def about(self):
        from htscore import report as R
        QMessageBox.about(
            self, "关于",
            f"<b>高通量筛选 · 板数据分析（96 / 384 / 1536）（桌面客户端）</b><br>"
            f"客户端 {CLIENT_VERSION}　计算内核 {R.APP_VERSION}<br><br>"
            "以 v4 为模板重做的原生桌面界面：不经过浏览器、不占用端口，"
            "所有计算在本机完成。<br><br>"
            "流程：导入 → 布局 → 化合物库 → 规则 → 报告")

    def closeEvent(self, ev):
        # 运行中禁止直接关闭，避免报告写一半
        run_page = getattr(self, "page_run", None)
        if run_page is not None and run_page.is_busy():
            QMessageBox.warning(self, "正在运行",
                                "分析正在进行，请等待完成后再关闭。")
            ev.ignore()
            return
        ev.accept()
