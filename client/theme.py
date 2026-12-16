# Copyright (c) 2026 Hongda Liao
# SPDX-License-Identifier: GPL-3.0-or-later
"""V2 界面主题：浅色 + 靛蓝主色（数据工具风格）。

设计规范（调研结论的落地）：
  - 4px/8px 栅格间距；6–8px 圆角；冷灰画布 + 白色卡片
  - 单一强调色：靛蓝 #4F46E5，只用于当前步骤、主按钮、选中态、进度
  - 卡片分层：1px 冷灰边框 + 柔和投影（不依赖深色边框）
  - 数字一律等宽字体；辅助文字加深保证可读
  - 语义色：通过 = 绿 #15803D；警告 = 琥珀 #B45309；失败 = 红 #B91C1C

注意（Windows 陷阱，沿用 V1 经验）：
  - 原生 widget / combo 弹层会吞全局 QSS，必须内联（PRIMARY_BTN、COMBO_VIEW_QSS）
  - QSS 不支持 box-shadow，投影用 QGraphicsDropShadowEffect 在 Card 上实现
"""
from __future__ import annotations

# ---------------------------------------------------------------- 色板
BG = "#F3F5F9"                   # 应用画布：冷灰，与白色卡片拉开层次
SURFACE = "#FFFFFF"              # 卡片 / 输入框
SUNKEN = "#F7F9FC"               # 卡片内的凹陷块（日志、预览、表头）

BORDER = "#DFE5EE"               # 分隔线 / 卡片描边
BORDER_STRONG = "#9AA6B8"        # 控件边框：需要一眼看见
TEXT = "#1E293B"
TEXT_MUTED = "#4B5A70"           # 辅助文字：加深，浅底上不发灰
TEXT_FAINT = "#7B879B"

ACCENT = "#4F46E5"               # 靛蓝 600
ACCENT_HOVER = "#4338CA"         # 700
ACCENT_PRESS = "#3730A3"         # 800
ACCENT_SOFT = "#EEF2FF"          # 50：chips / 选中底
ACCENT_SOFT_2 = "#E0E7FF"        # 100：更强的高亮
ACCENT_BORDER = "#C7D2FE"        # 200
ACCENT_TEXT = "#4338CA"          # 深靛蓝文字（放在 ACCENT_SOFT 上）

OK = "#15803D"
OK_SOFT = "#DCFCE7"
WARN = "#B45309"
WARN_SOFT = "#FEF3C7"
DANGER = "#B91C1C"
DANGER_SOFT = "#FEE2E2"
NEUTRAL_SOFT = "#EFF2F7"         # 卡片内的浅底块（Stat、内嵌区）

MONO = "Cascadia Mono, Consolas, JetBrains Mono, monospace"
UI = "Microsoft YaHei UI, Microsoft YaHei, Segoe UI"

# 主按钮内联样式：Windows 上全局 QSS 的属性选择器对 background
# 时灵时不灵（原生绘制接管与否取决于 polish 时序），内联最稳。
PRIMARY_BTN = f"""
QPushButton {{
    background: {ACCENT}; color: #FFFFFF;
    border: 1px solid {ACCENT}; border-radius: 8px;
    padding: 8px 18px; font-weight: 600;
}}
QPushButton:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton:pressed {{ background: {ACCENT_PRESS}; border-color: {ACCENT_PRESS}; }}
QPushButton:disabled {{ background: {BG}; border-color: {BORDER}; color: #98A2B3; }}
"""

# 下拉弹层（combo.view()）在 Windows 上走原生渲染，全局 QSS 的
# 「QComboBox QAbstractItemView」规则会被吞掉，表现为深灰底灰字。
# 直接给每个 view 挂内联样式，必定生效。
COMBO_VIEW_QSS = f"""
QListView {{
    background: {SURFACE}; color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    outline: none; padding: 4px;
}}
QListView::item {{
    padding: 6px 10px; min-height: 24px;
    color: {TEXT}; background: {SURFACE};
    border-radius: 5px;
}}
QListView::item:hover {{
    background: {ACCENT_SOFT}; color: {ACCENT_TEXT};
}}
QListView::item:selected {{
    background: {ACCENT_SOFT_2}; color: {ACCENT_TEXT}; font-weight: 600;
}}
QListView::item:selected:hover {{
    background: {ACCENT_SOFT_2}; color: {ACCENT_TEXT};
}}
"""


def style_combo(cb):
    """给 QComboBox 的下拉弹层挂内联样式（解决深灰底看不清的问题）。"""
    view = cb.view()
    if view is not None:
        view.setStyleSheet(COMBO_VIEW_QSS)
    return cb


QSS = f"""
QWidget {{
    font-family: "{UI}";
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QDialog {{ background: {BG}; }}

/* ---------------- 顶栏 ---------------- */
#AppBar {{
    background: {SURFACE};
    border-bottom: 1px solid {BORDER};
}}
#AppTitle {{ font-size: 15px; font-weight: 700; letter-spacing: 0.2px; }}
#AppSub {{ font-size: 11px; color: {TEXT_FAINT}; }}
#VersionChip {{
    background: {ACCENT_SOFT}; color: {ACCENT_TEXT};
    border: 1px solid {ACCENT_BORDER};
    border-radius: 6px; padding: 2px 8px;
    font-size: 11px; font-weight: 700; font-family: "{MONO}";
}}
#BrandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #6366F1, stop:1 {ACCENT});
    color: #FFFFFF; border-radius: 8px;
    font-size: 13px; font-weight: 800; letter-spacing: 0.5px;
}}

/* ---------------- 左侧步骤栏 ---------------- */
#SideBar {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
#SideCaption {{
    color: {TEXT_FAINT}; font-size: 11px; font-weight: 700;
    letter-spacing: 1.2px; padding-left: 8px;
}}
#StepFrame {{
    background: transparent;
    border-radius: 8px;
}}
#StepFrame[hover="true"] {{ background: {BG}; }}
#StepFrame[state="current"] {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT_BORDER};
}}
#StepBadge {{
    background: {NEUTRAL_SOFT}; color: {TEXT_MUTED};
    border-radius: 11px; min-width: 22px; max-width: 22px;
    min-height: 22px; max-height: 22px;
    font-size: 11px; font-weight: 700; font-family: "{MONO}";
}}
#StepBadge[state="current"] {{
    background: {ACCENT}; color: #FFFFFF;
}}
#StepBadge[state="done"] {{
    background: {OK_SOFT}; color: {OK};
}}
#StepTitle {{ font-size: 13px; color: {TEXT_MUTED}; font-weight: 500; }}
#StepTitle[state="current"] {{ color: {ACCENT_TEXT}; font-weight: 700; }}
#StepTitle[state="done"] {{ color: {TEXT}; font-weight: 500; }}

/* ---------------- 卡片 / 分区 ---------------- */
#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
#H1 {{ font-size: 19px; font-weight: 700; letter-spacing: 0.2px; }}
#H1Hint {{ font-size: 12px; color: {TEXT_MUTED}; }}
#SectionTitle {{
    font-size: 13px; font-weight: 700; color: {TEXT};
    padding-bottom: 2px;
}}
#Hint {{ font-size: 12px; color: {TEXT_MUTED}; }}
#Faint {{ font-size: 11px; color: {TEXT_FAINT}; }}
#RuleDesc {{
    font-family: "{MONO}"; font-size: 13px; color: {ACCENT_TEXT}; font-weight: 700;
    background: {ACCENT_SOFT}; border: 1px solid {ACCENT_BORDER};
    border-radius: 6px; padding: 7px 11px;
}}
QFrame#HLine {{ background: {BORDER}; max-height: 1px; border: none; }}

/* ---------------- 输入控件 ---------------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {ACCENT};
    background: {SURFACE};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{
    background: {BG}; color: {TEXT_FAINT};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    outline: none;
    show-decoration-selected: 1;
}}
QComboBox QAbstractItemView::item {{
    padding: 6px 10px;
    min-height: 24px;
    color: {TEXT};
    background: {SURFACE};
}}
QComboBox QAbstractItemView::item:hover {{
    background: {ACCENT_SOFT};
    color: {ACCENT_TEXT};
}}
QComboBox QAbstractItemView::item:selected {{
    background: {ACCENT_SOFT_2};
    color: {ACCENT_TEXT};
    font-weight: 600;
}}
QComboBox QAbstractItemView::item:hover:selected {{
    background: {ACCENT_SOFT_2};
    color: {ACCENT_TEXT};
    font-weight: 600;
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; border: none; }}

QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {BORDER_STRONG};
    background: {SURFACE};
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border: 1px solid {ACCENT};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {ACCENT}; border: 1px solid {ACCENT};
}}
QRadioButton::indicator:checked {{
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
                stop:0 #FFFFFF, stop:0.42 #FFFFFF, stop:0.5 {ACCENT}, stop:1 {ACCENT});
}}
QCheckBox:disabled, QRadioButton:disabled {{ color: {TEXT_FAINT}; }}
/* 选中项整体给一层浅底，避免在白卡片上看不出勾选了哪个 */
QCheckBox:checked, QRadioButton:checked {{
    background: {ACCENT_SOFT}; border-radius: 5px; padding: 3px 6px;
}}
QCheckBox:hover, QRadioButton:hover {{
    background: {BG}; border-radius: 5px; padding: 3px 6px;
}}

/* ---------------- 滑杆 ---------------- */
QSlider::groove:horizontal {{
    height: 6px; border: none; border-radius: 3px;
    background: {NEUTRAL_SOFT};
    border: 1px solid {BORDER};
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT}; border: none; border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: #FFFFFF; width: 16px; height: 16px;
    margin: -6px 0; border-radius: 8px;
    border: 2px solid {ACCENT};
}}
QSlider::handle:horizontal:hover {{ border-color: {ACCENT_HOVER}; }}
QSlider::handle:horizontal:disabled {{
    border-color: {BORDER_STRONG}; background: {BG};
}}

/* ---------------- 按钮 ---------------- */
QPushButton {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 7px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {SUNKEN}; border-color: {TEXT_FAINT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ background: {BG}; border-color: {BORDER}; color: {TEXT_FAINT}; }}
QPushButton[variant="primary"] {{
    background: {ACCENT}; color: #FFFFFF; border: 1px solid {ACCENT};
    font-weight: 600; padding: 8px 18px;
}}
QPushButton[variant="primary"]:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton[variant="primary"]:pressed {{ background: {ACCENT_PRESS}; border-color: {ACCENT_PRESS}; }}
QPushButton[variant="primary"]:disabled {{
    background: {BG}; border-color: {BORDER}; color: {TEXT_FAINT}; font-weight: 500;
}}
QPushButton[variant="ghost"] {{
    border: 1px solid transparent; background: transparent; color: {ACCENT_TEXT};
    padding: 5px 10px; font-weight: 600;
}}
QPushButton[variant="ghost"]:hover {{ background: {ACCENT_SOFT}; }}
QPushButton[variant="danger"] {{
    border: 1px solid {DANGER_SOFT}; color: {DANGER}; background: {SURFACE};
}}
QPushButton[variant="danger"]:hover {{ background: {DANGER_SOFT}; }}

/* ---------------- 表格 ---------------- */
QTableView, QTreeView, QListView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: transparent;
    selection-background-color: {ACCENT_SOFT_2};
    selection-color: {TEXT};
    alternate-background-color: {SUNKEN};
}}
QHeaderView::section {{
    background: {SUNKEN};
    color: {TEXT_MUTED};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 7px 9px;
    font-size: 12px;
    font-weight: 700;
}}
QTableView::item {{ padding: 3px 6px; border: none; }}
QTableView::item:selected {{ background: {ACCENT_SOFT_2}; }}

/* ---------------- 进度条 ---------------- */
QProgressBar {{
    background: {NEUTRAL_SOFT};
    border: 1px solid {BORDER};
    border-radius: 5px;
    height: 10px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #6366F1, stop:1 {ACCENT});
    border-radius: 4px;
}}

/* ---------------- 滚动条 ---------------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG}; border-radius: 5px; min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {BORDER_STRONG}; border-radius: 5px; min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{ background: {TEXT_FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------------- 其他 ---------------- */
QToolTip {{
    background: #111827; color: #F9FAFB; border: none;
    padding: 6px 9px; border-radius: 6px; font-size: 12px;
}}
QSplitter::handle {{ background: {BORDER}; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {TEXT_MUTED}; }}
QMenu {{ background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_TEXT}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
"""
