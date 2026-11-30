DARK_QSS = """
QWidget {
    background-color: #0E1119;
    color: #E9ECF5;
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 12px;
}
QMainWindow, QDialog { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
    stop:0 #111625, stop:0.6 #0D111C, stop:1 #090C14); }

/* ---------- sidebar ---------- */
QFrame#sidebar {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #171D2E, stop:1 #0F1420);
    border-right: 1px solid #232B40;
}
QPushButton#nav {
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
    text-align: left;
    padding: 11px 16px;
    border-radius: 8px;
    color: #A6AFC5;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#nav:hover { background: #1F2940; color: #FFFFFF; }
QPushButton#nav[active="true"] {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 rgba(57,255,20,0.20), stop:1 rgba(57,255,20,0.02));
    border-left: 3px solid #39FF14;
    color: #7BFF6A;
    font-weight: bold;
}

/* ---------- top bar ---------- */
QFrame#topbar {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 rgba(24,31,49,0.98), stop:1 rgba(14,18,29,0.98));
    border-bottom: 1px solid #232B40;
}
QFrame#content {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 #101520, stop:1 #0B0E16);
    border-radius: 18px;
    border: 1px solid #1D2436;
}

/* ---------- cards ---------- */
QFrame#card {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 #1B2233, stop:1 #131824);
    border: 1px solid #29314A;
    border-radius: 16px;
}
QFrame#card:hover { border: 1px solid #3A456B; }
QFrame#hero {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 #1B2B4D, stop:0.55 #162040, stop:1 #0F1424);
    border: 1px solid #2C3D66;
    border-radius: 20px;
}
QFrame#chip {
    background: #1E263B;
    border: 1px solid #2E3956;
    border-radius: 12px;
}

/* ---------- buttons ---------- */
QPushButton {
    background: #232C42;
    border: 1px solid #33405F;
    border-radius: 9px;
    padding: 8px 14px;
    color: #E9ECF5;
}
QPushButton:hover { background: #2C3855; border-color: #4A5A85; }
QPushButton:pressed { background: #1B2337; }
QPushButton:disabled { background: #181D2B; color: #5E687E; border-color: #232A3B; }
QPushButton#primary {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #39FF14, stop:1 #19C95E);
    color: #07160A;
    font-weight: bold;
    border: none;
    padding: 9px 18px;
}
QPushButton#primary:hover { background: #6BFF4F; }
QPushButton#ghost {
    background: transparent;
    border: 1px solid #33405F;
    color: #B9C4DA;
}
QPushButton#ghost:hover { background: #1D263B; }
QPushButton#danger {
    background: #3A1F2A; border: 1px solid #6B3045; color: #FF9BAB;
}

/* ---------- inputs ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {
    background: #121826;
    border: 1px solid #2A3349;
    border-radius: 9px;
    padding: 7px 10px;
    color: #E9ECF5;
    selection-background-color: #395FD9;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid #39FF14;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: #182033;
    color: #FFFFFF;
    border: 1px solid #33405F;
    selection-background-color: #2F7D46;
    selection-color: #FFFFFF;
    padding: 4px;
}

/* ---------- labels ---------- */
QLabel { background: transparent; }
QLabel#title { font-size: 23px; font-weight: bold; color: #F5F7FF; }
QLabel#section { font-size: 15px; font-weight: bold; color: #DCE3F5; }
QLabel#subtitle, QLabel#muted { color: #8E9AB5; font-size: 11px; }
QLabel#ok { color: #39FF14; }
QLabel#bad { color: #FF6B7A; }
QLabel#warn { color: #FFC857; }
QLabel#brand { font-size: 18px; font-weight: bold; color: #F5F7FF; }
QLabel#brandSub { font-size: 10px; color: #6E7C99; letter-spacing: 2px; }

/* ---------- tabs ---------- */
QTabWidget::pane {
    border: 1px solid #26304A;
    border-radius: 12px;
    background: #111725;
}
QTabBar::tab {
    background: transparent;
    color: #8793AD;
    padding: 9px 18px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: #7BFF6A; border-bottom: 2px solid #39FF14; }
QTabBar::tab:hover { color: #FFFFFF; }

/* ---------- tables ---------- */
QTableWidget {
    background: #111725;
    alternate-background-color: #151C2C;
    gridline-color: #232C42;
    border: 1px solid #26304A;
    border-radius: 10px;
    selection-background-color: #2A4A6B;
}
QHeaderView::section {
    background: #1A2235;
    color: #9FABCA;
    border: none;
    border-bottom: 1px solid #33405F;
    padding: 8px;
    font-weight: bold;
}
QTableWidget::item { padding: 5px; }

/* ---------- trees & icon views ---------- */
QTreeWidget, QListWidget {
    background: #101726;
    border: 1px solid #26304A;
    border-radius: 10px;
    color: #C7D2E4;
    outline: none;
    padding: 4px;
}
QTreeWidget::item { padding: 6px 4px; border-radius: 6px; }
QTreeWidget::item:hover, QListWidget::item:hover { background: #1A2438; }
QTreeWidget::item:selected, QListWidget::item:selected {
    background: #24402C; color: #8CFF77;
}
QTreeWidget::branch { background: transparent; }
QListWidget#grid { padding: 8px; }
QListWidget#grid::item {
    padding: 8px; margin: 4px; border: 1px solid transparent; border-radius: 10px;
}
QListWidget#grid::item:hover { background: #182236; border-color: #2C3D66; }
QListWidget#grid::item:selected {
    background: #1E3628; color: #8CFF77; border-color: #39FF14;
}
QPushButton:checked {
    background: #22402D; border-color: #39FF14; color: #8CFF77;
}
QPushButton#ghost:checked {
    background: #22402D; border-color: #39FF14; color: #8CFF77;
}

/* ---------- misc ---------- */
QProgressBar {
    background: #151C2C; border: 1px solid #29314A;
    border-radius: 6px; height: 10px; text-align: center;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #39FF14, stop:1 #19C95E);
    border-radius: 6px;
}
QScrollBar:vertical { background: #0F1420; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2C3855; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QStatusBar { background: #101623; color: #8E9AB5; border-top: 1px solid #232B40; }
QCheckBox { spacing: 8px; color: #C4CDDF; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid #3A4666; background: #141A29; }
QCheckBox::indicator:checked { background: #39FF14; border-color: #39FF14; }
QToolTip { background: #1B2438; color: #E9ECF5; border: 1px solid #3A4666; padding: 4px; }
QMenu { background: #182033; border: 1px solid #33405F; color: #E9ECF5; }
QMenu::item:selected { background: #2F7D46; color: #FFFFFF; }
"""

ACCENTS = {
    "green": "#39FF14",
    "cyan": "#22D3EE",
    "purple": "#A78BFA",
    "amber": "#FFC857",
    "red": "#FF6B7A",
    "blue": "#60A5FA",
}
