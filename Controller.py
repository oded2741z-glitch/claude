import sys
import os
import time
import keyboard
from PyQt5.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QPushButton, QComboBox, QLabel, QMessageBox, QGridLayout)
from PyQt5.QtCore import Qt, QTimer

CONFIG_FILE = "config.txt"

def load_config():
    config = {
        "shared_path": ".",
        "machines": "PC-1"
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    if '=' in line:
                        k, v = line.strip().split('=', 1)
                        config[k] = v.strip()
        except Exception: pass
    return config

def load_targets(shared_path):
    targets = []
    targets_file = os.path.join(shared_path, "targets.txt")
    if os.path.exists(targets_file):
        try:
            with open(targets_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if '|' in line:
                        name, url = line.strip().split('|', 1)
                        targets.append((name, url))
        except Exception: pass
    return targets

def load_state(state_file):
    state = {}
    if os.path.exists(state_file):
        try:
            with open(state_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if '=' in line:
                        k, v = line.strip().split('=', 1)
                        state[k] = v.strip()
        except Exception: pass
    return state

def parse_index(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1

def write_state_file(state_file, state):
    temp_file = f"{state_file}.{os.getpid()}.tmp"
    try:
        with open(temp_file, 'w', encoding='utf-8') as f:
            for k, v in state.items():
                f.write(f"{k}={v}\n")
        for attempt in range(5):
            try:
                os.replace(temp_file, state_file)
                return True
            except PermissionError:
                time.sleep(0.05)
    except OSError:
        pass
    try:
        os.remove(temp_file)
    except OSError:
        pass
    return False

class TitleBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(10, 5, 10, 5)

        self.title_label = QLabel("Network Controller")
        self.title_label.setObjectName("Title")

        self.btn_help = QPushButton("Help")
        self.btn_help.setObjectName("HelpButton")
        self.btn_help.clicked.connect(self.show_help)

        self.btn_quit = QPushButton("Quit")
        self.btn_quit.setObjectName("QuitButton")
        self.btn_quit.clicked.connect(self.parent.close)

        self.layout.addWidget(self.title_label)
        self.layout.addStretch()
        self.layout.addWidget(self.btn_help)
        self.layout.addSpacing(10)
        self.layout.addWidget(self.btn_quit)
        self.startPos = None

    def show_help(self):
        msg = QMessageBox(self.parent)
        msg.setWindowTitle("Help")
        msg.setText("Controller Instructions:\n\n- Select Target PC from the dropdown.\n- Assign streams for screens 1-4.\n- Click a 'Max' button next to a screen to enlarge it.\n- Click it again to return to 4 screens.\n- F4 hides/shows this window.")
        msg.setStyleSheet("""
            QMessageBox { background-color: #121212; color: #FFFFFF; font-family: 'Consolas'; border: 1px solid #389379; }
            QPushButton { background-color: #FF0000; color: #FFFFFF; font-weight: bold; padding: 5px 15px; border: none; }
            QPushButton:hover { background-color: #CC0000; }
        """)
        msg.exec_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.startPos = event.globalPos()

    def mouseMoveEvent(self, event):
        if self.startPos:
            delta = event.globalPos() - self.startPos
            self.parent.move(self.parent.pos() + delta)
            self.startPos = event.globalPos()

    def mouseReleaseEvent(self, event):
        self.startPos = None

class ControllerApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.resize(650, 300) # הרחבתי קצת את החלון כדי שיכיל את הכפתורים בצד
        
        self.config = load_config()
        self.shared_path = self.config.get("shared_path", ".")
        self.machines = [m.strip() for m in self.config.get("machines", "PC-1").split(",")]
        self.targets = load_targets(self.shared_path)
        
        self.current_pc = self.machines[0] if self.machines else "PC-1"
        self.state_file = os.path.join(self.shared_path, f"state_{self.current_pc}.txt")
        
        self.current_fs = -1
        self.combos = []
        self.max_buttons = []
        self.loading_state = False
        self.last_state_mtime = 0
        self.save_failed = False

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(15)
        
        self.title_bar = TitleBar(self)
        self.main_layout.addWidget(self.title_bar)

        self.setup_ui()
        
        self.watermark = QLabel("oT", self)
        self.watermark.setObjectName("Watermark")
        
        keyboard.on_press_key("F4", lambda _: QTimer.singleShot(0, self.toggle_visibility))
        self.apply_stylesheet()
        
        self.sync_ui_from_state()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_state_for_updates)
        self.timer.start(500)

    def setup_ui(self):
        content_layout = QVBoxLayout()
        content_layout.setContentsMargins(20, 10, 20, 20)
        
        pc_layout = QHBoxLayout()
        pc_label = QLabel("Target PC:")
        pc_label.setObjectName("SectionTitle")
        
        self.pc_combo = QComboBox()
        for m in self.machines:
            self.pc_combo.addItem(m)
        self.pc_combo.currentIndexChanged.connect(self.change_pc)
        
        pc_layout.addWidget(pc_label)
        pc_layout.addWidget(self.pc_combo)
        pc_layout.addStretch()
        content_layout.addLayout(pc_layout)
        content_layout.addSpacing(10)
        
        screens_label = QLabel("Assign Streams & Control:")
        screens_label.setObjectName("SectionTitle")
        content_layout.addWidget(screens_label)
        
        grid_layout = QGridLayout()
        grid_layout.setSpacing(10)
        
        for i in range(4):
            lbl = QLabel(f"Screen {i+1}:")
            
            combo = QComboBox()
            combo.addItem("None", "")
            for name, url in self.targets:
                combo.addItem(name, url)
            combo.currentIndexChanged.connect(self.save_state)
            self.combos.append(combo)
            
            # כפתור ה-Max בצמוד לתיבת הבחירה
            btn_max = QPushButton("Max")
            btn_max.setFixedWidth(60)
            btn_max.clicked.connect(lambda checked, idx=i: self.toggle_fullscreen(idx))
            self.max_buttons.append(btn_max)
            
            row = i // 2
            col_offset = (i % 2) * 3
            grid_layout.addWidget(lbl, row, col_offset)
            grid_layout.addWidget(combo, row, col_offset + 1)
            grid_layout.addWidget(btn_max, row, col_offset + 2)
            
        content_layout.addLayout(grid_layout)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.hide()
        content_layout.addWidget(self.error_label)
        content_layout.addStretch()
        
        self.main_layout.addLayout(content_layout)

    def change_pc(self):
        self.current_pc = self.pc_combo.currentText()
        self.state_file = os.path.join(self.shared_path, f"state_{self.current_pc}.txt")
        self.sync_ui_from_state()

    def get_state_mtime(self):
        try:
            return os.path.getmtime(self.state_file)
        except OSError:
            return 0

    def check_state_for_updates(self):
        self.update_error_label()
        if any(combo.view().isVisible() for combo in self.combos):
            return
        mtime = self.get_state_mtime()
        if mtime and mtime != self.last_state_mtime and load_state(self.state_file):
            self.sync_ui_from_state()

    def update_error_label(self):
        if self.save_failed:
            message = "Last change was not saved. Check the shared folder."
        elif not os.path.isdir(self.shared_path):
            message = "Shared folder is not available."
        else:
            message = ""
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def sync_ui_from_state(self):
        mtime = self.get_state_mtime()
        state = load_state(self.state_file)
        self.last_state_mtime = mtime if state else 0
        self.loading_state = True
        
        for i in range(4):
            url = state.get(str(i), "")
            idx = self.combos[i].findData(url)
            if idx >= 0:
                self.combos[i].setCurrentIndex(idx)
            else:
                self.combos[i].setCurrentIndex(0)
                
        self.current_fs = parse_index(state.get("fullscreen", "-1"))
        self.update_button_colors()
        self.loading_state = False

    def toggle_fullscreen(self, index):
        """פונקציה שמפעילה ומכבה את מצב מסך מלא לאותו מסך"""
        if self.current_fs == index:
            # אם לחצו על אותו כפתור פעמיים, בטל מסך מלא (חזור לגריד)
            self.current_fs = -1
        else:
            # הפעל מסך מלא למסך הנבחר
            self.current_fs = index
            
        self.update_button_colors()
        self.save_state()

    def update_button_colors(self):
        """צובע את הכפתור הפעיל בירוק, ומחזיר את השאר לאפור"""
        for i, btn in enumerate(self.max_buttons):
            if i == self.current_fs:
                btn.setStyleSheet("background-color: #389379; color: #121212;")
            else:
                btn.setStyleSheet("") # מחזיר לעיצוב הסטנדרטי מתוך ה-Stylesheet

    def save_state(self):
        if self.loading_state:
            return 
            
        state = {}
        for i in range(4):
            state[str(i)] = self.combos[i].currentData() or ""
            
        state['fullscreen'] = str(self.current_fs)
        state['blackout'] = "False"
        
        self.save_failed = not write_state_file(self.state_file, state)
        self.last_state_mtime = 0 if self.save_failed else self.get_state_mtime()
        self.update_error_label()

    def toggle_visibility(self):
        if self.isHidden():
            self.show()
            self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
            self.show()
            QTimer.singleShot(500, self.remove_topmost)
        else: 
            self.hide()

    def remove_topmost(self):
        was_hidden = self.isHidden()
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        if not was_hidden:
            self.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.watermark.move(self.width() - 30, self.height() - 30)

    def apply_stylesheet(self):
        self.setStyleSheet("""
            QWidget { 
                background-color: #121212; 
                color: #FFFFFF; 
                font-family: 'Consolas'; 
                border: 1px solid #389379;
            }
            QLabel { border: none; }
            QLabel#ErrorLabel { color: #FF0000; font-weight: bold; }
            QLabel#Title { color: #389379; font-weight: bold; font-size: 14px; }
            QLabel#SectionTitle { color: #389379; font-weight: bold; font-size: 12px; margin-bottom: 5px; }
            
            QPushButton { 
                background-color: #333333; 
                color: #FFFFFF; 
                border: none; 
                padding: 6px 10px; 
                font-weight: bold; 
            }
            QPushButton:hover { background-color: #444444; }
            
            QPushButton#QuitButton { background-color: #333333; }
            QPushButton#QuitButton:hover { background-color: #FF0000; }
            QPushButton#HelpButton { background-color: #333333; }
            QPushButton#HelpButton:hover { background-color: #389379; }
            
            QComboBox {
                background-color: #333333;
                color: #FFFFFF;
                border: 1px solid #333333;
                padding: 5px;
                min-width: 140px;
            }
            QComboBox::drop-down { border: none; }
            
            QLabel#Watermark { 
                color: #389379; 
                font-size: 14px; 
                font-weight: bold;
                background: transparent;
                border: none;
            }
        """)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = ControllerApp()
    window.show()
    sys.exit(app.exec_())