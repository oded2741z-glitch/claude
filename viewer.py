import sys
import os
import time
import keyboard
from PyQt5.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QPushButton, QComboBox, QLabel, QStackedWidget,
                             QSplitter, QFrame, QSizePolicy)
from PyQt5.QtCore import Qt, QTimer, QByteArray, QUrl
from PyQt5.QtWebEngineWidgets import QWebEngineView

TARGETS_FILE = "targets.txt"
CONFIG_FILE = "config.txt"
STATE_FILE = "state.txt"
SNAPSHOTS_DIR = "snapshots"

if not os.path.exists(SNAPSHOTS_DIR):
    os.makedirs(SNAPSHOTS_DIR)

def load_targets():
    targets = []
    if os.path.exists(TARGETS_FILE):
        try:
            with open(TARGETS_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    if '|' in line:
                        name, url = line.strip().split('|', 1)
                        targets.append({"name": name, "url": url})
        except Exception: pass
    return targets

def load_config():
    config = {
        "width": "1200", "height": "800", 
        "main_split": "", "top_split": "", "bot_split": "",
        "hide_controls": "False", "single_screen": "False",
        "stretch_video": "False"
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

def update_config_in_file(updates):
    config_map = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    if '=' in line:
                        k, v = line.strip().split('=', 1)
                        config_map[k] = v.strip()
        except Exception: pass
            
    for k, v in updates.items():
        config_map[k] = str(v)
        
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            for k, v in config_map.items():
                f.write(f"{k}={v}\n")
    except Exception: pass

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

class TopRightResizeGrip(QWidget):
    """נקודת אחיזה צפה בפינה הימנית העליונה"""
    def __init__(self, main_window, target_widget):
        super().__init__()
        self.main_window = main_window
        self.target_widget = target_widget
        self.setFixedSize(26, 26)
        self.setCursor(Qt.SizeBDiagCursor)
        self.setStyleSheet("background-color: #389379; border: none;")
        self._resizing = False
        self.center_pos = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("⤢")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet("color: #121212; font-size: 16px; font-weight: bold; background: transparent; border: none;")
        layout.addWidget(lbl)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._resizing = True
            self.center_pos = self.target_widget.mapToGlobal(self.target_widget.rect().center())
            event.accept()

    def mouseMoveEvent(self, event):
        if self._resizing:
            mouse_x = event.globalPos().x()
            mouse_y = event.globalPos().y()
            
            new_w = max(400, int(abs(mouse_x - self.center_pos.x()) * 2))
            new_h = max(300, int(abs(mouse_y - self.center_pos.y()) * 2))
            
            self.target_widget.setFixedSize(new_w, new_h)
            self.main_window.fs_container.setFixedSize(new_w, new_h)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._resizing = False
        new_w = self.target_widget.width()
        new_h = self.target_widget.height()
        update_config_in_file({"width": new_w, "height": new_h})
        self.main_window.current_config["width"] = str(new_w)
        self.main_window.current_config["height"] = str(new_h)
        self.main_window.last_config_mtime = self.main_window.get_mtime(CONFIG_FILE)
        event.accept()

class GridContainer(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(2, 2, 2, 2)
        self.layout.setSpacing(0)
        
        self.header_widget = QWidget()
        self.header_widget.setFixedHeight(26)
        self.header_layout = QHBoxLayout(self.header_widget)
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setSpacing(0)
        
        self.header_layout.addStretch()
        self.layout.addWidget(self.header_widget)

class ScreenWidget(QWidget):
    def __init__(self, main_window, index):
        super().__init__()
        self.main_window = main_window
        self.screen_index = index
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(5)
        
        self.controls_container = QWidget()
        self.controls_layout = QHBoxLayout(self.controls_container)
        self.controls_layout.setContentsMargins(0, 0, 0, 0)
        
        self.combo_box = QComboBox()
        self.combo_box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.combo_box.setMinimumWidth(30) 
        self.combo_box.currentIndexChanged.connect(self.on_combo_changed)
        
        self.btn_fullscreen = QPushButton("⤢")
        self.btn_fullscreen.setObjectName("MaxButton")
        self.btn_fullscreen.setFixedSize(26, 26)
        self.btn_fullscreen.clicked.connect(self.request_fullscreen)
        
        self.controls_layout.addWidget(self.combo_box)
        self.controls_layout.addWidget(self.btn_fullscreen)
        
        self.video_frame = QWebEngineView()
        self.video_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.video_frame.setHtml("<body style='background-color: #121212; margin: 0;'></body>")
        self.video_frame.loadFinished.connect(lambda ok: self.apply_stretch() if ok else None)
        
        self.layout.addWidget(self.controls_container)
        self.layout.addWidget(self.video_frame)
        
        self.raw_url = ""
        self.current_url = ""
        self.set_controls_visibility(self.main_window.current_config.get("hide_controls") != "True")

    def on_combo_changed(self):
        url = self.combo_box.currentData()
        self.load_url(url)
        self.main_window.sync_to_state_file(self.screen_index)

    def update_combo_silently(self, raw_url):
        self.combo_box.blockSignals(True)
        idx = self.combo_box.findData(raw_url)
        if idx >= 0:
            self.combo_box.setCurrentIndex(idx)
        else:
            self.combo_box.setCurrentIndex(0)
        self.combo_box.blockSignals(False)

    def load_url(self, raw_url):
        self.raw_url = raw_url
        url = raw_url
        
        if url and "://" not in url:
            url = "http://" + url
            
        if url != self.current_url:
            self.current_url = url
            if url:
                self.video_frame.load(QUrl(url))
            else:
                self.video_frame.setHtml("<body style='background-color: #121212; margin: 0;'></body>")
                
            if getattr(self.main_window, 'current_fs_index', -1) == self.screen_index:
                self.main_window.apply_fullscreen_internal(self.screen_index, self.current_url)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.apply_stretch()

    def apply_stretch(self):
        if self.main_window.current_config.get("stretch_video") == "True" and self.current_url:
            js = """
            var style = document.createElement('style');
            style.innerHTML = 'html, body { width: 100%; height: 100%; margin: 0; padding: 0; overflow: hidden; background-color: #121212; } img, video, iframe { width: 100vw !important; height: 100vh !important; object-fit: fill !important; }';
            document.head.appendChild(style);
            """
            self.video_frame.page().runJavaScript(js)

    def set_controls_visibility(self, visible):
        self.controls_container.setVisible(visible)

    def update_targets_list(self, targets):
        current_text = self.combo_box.currentText()
        
        self.combo_box.blockSignals(True)
        self.combo_box.clear()
        self.combo_box.addItem("Select Target", "")
        
        for target in targets:
            self.combo_box.addItem(target["name"], target["url"])
            
        index = self.combo_box.findText(current_text)
        if index >= 0:
            self.combo_box.setCurrentIndex(index)
        else:
            self.combo_box.setCurrentIndex(0)
            
        self.combo_box.blockSignals(False)

    def request_fullscreen(self):
        if self.main_window.current_fs_index == self.screen_index:
            self.main_window.current_fs_index = -1
        else:
            self.main_window.current_fs_index = self.screen_index
            
        self.main_window.sync_to_state_file()
        self.main_window.apply_fullscreen_internal(self.main_window.current_fs_index, self.current_url)

    def take_snapshot(self):
        if self.current_url and not self.main_window.is_blackout:
            timestamp = int(time.time())
            filename = os.path.join(os.getcwd(), SNAPSHOTS_DIR, f"snap_screen_{self.screen_index+1}_{timestamp}.png")
            pixmap = self.video_frame.grab()
            pixmap.save(filename, "PNG")


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("MainWindow")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        
        self.current_config = load_config()
        self.pc_id = self.current_config.get("pc_id", "PC-1")
        self.shared_path = self.current_config.get("shared_path", ".")
        self.state_file = os.path.join(self.shared_path, f"state_{self.pc_id}.txt")
        self.targets_file = os.path.join(self.shared_path, "targets.txt")
        
        self.shared_targets = self.load_network_targets()
        self.screens = []
        
        self.is_blackout = False
        self.is_single_screen = False
        self.current_fs_index = -1
        initial_state = self.load_network_state()
        self.processed_snap_ts = initial_state.get("snap_ts", "0")
        self.processed_osd_ts = initial_state.get("osd_ts", "0")

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        
        self.stacked_widget = QStackedWidget()
        self.main_layout.addWidget(self.stacked_widget)
        
        self.setup_grid_page()
        self.setup_fullscreen_page()
        
        self.osd_label = QLabel("", self)
        self.osd_label.setObjectName("OSDLabel")
        self.osd_label.setAlignment(Qt.AlignCenter)
        self.osd_label.hide()
        self.osd_timer = QTimer(self)
        self.osd_timer.setSingleShot(True)
        self.osd_timer.timeout.connect(self.osd_label.hide)
        
        self.watermark = QPushButton("oT", self)
        self.watermark.setObjectName("Watermark")
        self.watermark.setCursor(Qt.PointingHandCursor)
        self.watermark.clicked.connect(self.close)
        
        keyboard.on_press_key("F4", lambda _: QTimer.singleShot(0, self.toggle_visibility))
        keyboard.on_press_key("F5", lambda _: QTimer.singleShot(0, self.close))
        
        self.apply_stylesheet()
        self.set_single_screen_mode(self.current_config.get("single_screen") == "True")
        
        self.last_targets_mtime = self.get_mtime(self.targets_file)
        self.last_config_mtime = self.get_mtime(CONFIG_FILE)
        self.last_state_mtime = 0
        
        self.sync_from_state_file()
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_files_for_updates)
        self.timer.start(500) 

    def setup_grid_page(self):
        self.grid_page = QWidget()
        self.grid_page_layout = QVBoxLayout(self.grid_page)
        self.grid_page_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_page_layout.setAlignment(Qt.AlignCenter) 
        
        self.grid_container = GridContainer(self.grid_page)
        self.grid_container.setObjectName("GridContainer")
        self.grid_container.setFixedSize(int(self.current_config.get("width", "1200")), int(self.current_config.get("height", "800")))
        
        self.resize_grip_grid = TopRightResizeGrip(self, self.grid_container)
        self.grid_container.header_layout.addWidget(self.resize_grip_grid)
        
        self.main_splitter = QSplitter(Qt.Vertical)
        self.main_splitter.splitterMoved.connect(self.trigger_all_stretches)
        self.top_splitter = QSplitter(Qt.Horizontal)
        self.top_splitter.splitterMoved.connect(self.trigger_all_stretches)
        self.bottom_splitter = QSplitter(Qt.Horizontal)
        self.bottom_splitter.splitterMoved.connect(self.trigger_all_stretches)
        
        self.main_splitter.setOpaqueResize(False)
        self.top_splitter.setOpaqueResize(False)
        self.bottom_splitter.setOpaqueResize(False)
        
        for i in range(2):
            screen = ScreenWidget(self, i)
            screen.update_targets_list(self.shared_targets)
            self.screens.append(screen)
            self.top_splitter.addWidget(screen)
            
        for i in range(2, 4):
            screen = ScreenWidget(self, i)
            screen.update_targets_list(self.shared_targets)
            self.screens.append(screen)
            self.bottom_splitter.addWidget(screen)
            
        self.main_splitter.addWidget(self.top_splitter)
        self.main_splitter.addWidget(self.bottom_splitter)
        
        if self.current_config.get("main_split"):
            self.main_splitter.restoreState(QByteArray.fromHex(self.current_config["main_split"].encode('utf-8')))
        if self.current_config.get("top_split"):
            self.top_splitter.restoreState(QByteArray.fromHex(self.current_config["top_split"].encode('utf-8')))
        if self.current_config.get("bot_split"):
            self.bottom_splitter.restoreState(QByteArray.fromHex(self.current_config["bot_split"].encode('utf-8')))
        
        self.grid_container.layout.addWidget(self.main_splitter)
        self.grid_page_layout.addWidget(self.grid_container)
        self.stacked_widget.addWidget(self.grid_page)

    def setup_fullscreen_page(self):
        self.fullscreen_page = QWidget()
        self.fullscreen_page_layout = QVBoxLayout(self.fullscreen_page)
        self.fullscreen_page_layout.setContentsMargins(0, 0, 0, 0)
        self.fullscreen_page_layout.setAlignment(Qt.AlignCenter)
        
        self.fs_container = GridContainer(self.fullscreen_page)
        self.fs_container.setObjectName("Container")
        self.fs_container.setFixedSize(int(self.current_config.get("width", "1200")), int(self.current_config.get("height", "800")))
        
        self.resize_grip_fs = TopRightResizeGrip(self, self.fs_container)
        self.fs_container.header_layout.addWidget(self.resize_grip_fs)
        
        self.fs_top_bar = QHBoxLayout()
        self.btn_fs_close = QPushButton("✖ Close")
        self.btn_fs_close.setObjectName("QuitButton")
        self.btn_fs_close.clicked.connect(self.close_fullscreen_manual)
        self.fs_top_bar.addStretch()
        self.fs_top_bar.addWidget(self.btn_fs_close)
        
        self.fs_top_bar_widget = QWidget()
        self.fs_top_bar_widget.setLayout(self.fs_top_bar)
        self.fs_top_bar_widget.setVisible(self.current_config.get("hide_controls") != "True")
        
        self.fs_video_frame = QWebEngineView()
        self.fs_video_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.fs_video_frame.setHtml("<body style='background-color: #121212; margin: 0;'></body>")
        self.fs_video_frame.loadFinished.connect(lambda ok: self.apply_fs_stretch() if ok else None)
        
        self.fs_container.layout.addWidget(self.fs_top_bar_widget)
        self.fs_container.layout.addWidget(self.fs_video_frame)
        self.fullscreen_page_layout.addWidget(self.fs_container)
        self.stacked_widget.addWidget(self.fullscreen_page)

    def load_network_targets(self):
        targets = []
        if os.path.exists(self.targets_file):
            try:
                with open(self.targets_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        if '|' in line:
                            name, url = line.strip().split('|', 1)
                            targets.append({"name": name, "url": url})
            except Exception: pass
        return targets

    def load_network_state(self):
        state = {}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        if '=' in line:
                            k, v = line.strip().split('=', 1)
                            state[k] = v.strip()
            except Exception: pass
        return state

    def save_network_state(self, state_dict):
        write_state_file(self.state_file, state_dict)

    def trigger_all_stretches(self, pos=0, index=0):
        for screen in self.screens:
            screen.apply_stretch()

    def get_mtime(self, filepath):
        return os.path.getmtime(filepath) if os.path.exists(filepath) else 0

    def set_single_screen_mode(self, is_single):
        self.is_single_screen = is_single
        if is_single:
            self.screens[1].hide()
            self.bottom_splitter.hide()
            for i in range(1, 4):
                self.screens[i].load_url("")
        else:
            self.screens[1].show()
            self.bottom_splitter.show()
            self.sync_from_state_file()

    def sync_to_state_file(self, changed_index=None):
        state = self.load_network_state()
        for i, screen in enumerate(self.screens):
            if i == changed_index or str(i) not in state:
                state[str(i)] = screen.raw_url or ""
        state['fullscreen'] = str(self.current_fs_index)
        state['blackout'] = str(self.is_blackout)
        self.save_network_state(state)
        self.last_state_mtime = self.get_mtime(self.state_file)

    def sync_from_state_file(self):
        state = self.load_network_state()
        if not state:
            return False
        
        self.is_blackout = (state.get('blackout', 'False') == 'True')
        
        for i in range(4):
            raw_url = "" if self.is_blackout else state.get(str(i), "")
            if self.is_single_screen and i > 0:
                raw_url = ""
                
            self.screens[i].update_combo_silently(raw_url)
            self.screens[i].load_url(raw_url)
                
        new_fs = parse_index(state.get('fullscreen', '-1'))
        if new_fs != self.current_fs_index:
            self.current_fs_index = new_fs
            if new_fs >= 0 and new_fs < 4:
                self.apply_fullscreen_internal(new_fs, self.screens[new_fs].current_url)
            else:
                self.apply_fullscreen_internal(-1, "")
                
        snap_ts = state.get('snap_ts', '0')
        if snap_ts != self.processed_snap_ts:
            self.processed_snap_ts = snap_ts
            snap_target = parse_index(state.get('snap_target', '-1'))
            if snap_target >= 0 and snap_target < 4:
                self.screens[snap_target].take_snapshot()
                
        osd_ts = state.get('osd_ts', '0')
        if osd_ts != self.processed_osd_ts:
            self.processed_osd_ts = osd_ts
            osd_msg = state.get('osd_msg', '')
            if osd_msg:
                self.show_osd_message(osd_msg)
        return True

    def show_osd_message(self, message):
        self.osd_label.setText(message)
        self.osd_label.adjustSize()
        self.osd_label.move(
            int((self.width() - self.osd_label.width()) / 2),
            self.height() - self.osd_label.height() - 50
        )
        self.osd_label.show()
        self.osd_label.raise_()
        self.osd_timer.start(5000) 

    def check_files_for_updates(self):
        curr_targets = self.get_mtime(self.targets_file)
        if curr_targets and curr_targets != self.last_targets_mtime:
            self.last_targets_mtime = curr_targets
            self.shared_targets = self.load_network_targets()
            for screen in self.screens:
                screen.update_targets_list(self.shared_targets)
                
        curr_config = self.get_mtime(CONFIG_FILE)
        if curr_config != self.last_config_mtime:
            self.last_config_mtime = curr_config
            new_config = load_config()
            
            if new_config.get("width") != self.current_config.get("width") or new_config.get("height") != self.current_config.get("height"):
                new_w = int(new_config.get("width", "1200"))
                new_h = int(new_config.get("height", "800"))
                self.grid_container.setFixedSize(new_w, new_h)
                self.fs_container.setFixedSize(new_w, new_h)
                
            if new_config.get("hide_controls") != self.current_config.get("hide_controls"):
                controls_visible = (new_config.get("hide_controls") != "True")
                for screen in self.screens:
                    screen.set_controls_visibility(controls_visible)
                self.fs_top_bar_widget.setVisible(controls_visible)

            if new_config.get("single_screen") != self.current_config.get("single_screen"):
                self.set_single_screen_mode(new_config.get("single_screen") == "True")
                
            if new_config.get("stretch_video") != self.current_config.get("stretch_video"):
                self.current_config["stretch_video"] = new_config.get("stretch_video")
                for screen in self.screens:
                    screen.apply_stretch()
                self.apply_fs_stretch()
                
            self.current_config = new_config
                
        curr_state = self.get_mtime(self.state_file)
        if curr_state and curr_state != self.last_state_mtime:
            if self.sync_from_state_file():
                self.last_state_mtime = curr_state

    def closeEvent(self, event):
        main_s = self.main_splitter.saveState().toHex().data().decode('utf-8')
        top_s = self.top_splitter.saveState().toHex().data().decode('utf-8')
        bot_s = self.bottom_splitter.saveState().toHex().data().decode('utf-8')
        update_config_in_file({
            "width": self.grid_container.width(),
            "height": self.grid_container.height(),
            "main_split": main_s,
            "top_split": top_s,
            "bot_split": bot_s
        })
        
        for screen in self.screens:
            screen.video_frame.setHtml("")
        self.fs_video_frame.setHtml("")
        
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.watermark.adjustSize()
        self.watermark.move(self.width() - self.watermark.width() - 20, self.height() - self.watermark.height() - 20)
        self.apply_fs_stretch()
        if not self.osd_label.isHidden():
            self.osd_label.move(
                int((self.width() - self.osd_label.width()) / 2),
                self.height() - self.osd_label.height() - 50
            )

    def apply_fs_stretch(self):
        if self.current_config.get("stretch_video") == "True":
            js = """
            var style = document.createElement('style');
            style.innerHTML = 'html, body { width: 100%; height: 100%; margin: 0; padding: 0; overflow: hidden; background-color: #121212; } img, video, iframe { width: 100vw !important; height: 100vh !important; object-fit: fill !important; }';
            document.head.appendChild(style);
            """
            self.fs_video_frame.page().runJavaScript(js)

    def apply_fullscreen_internal(self, index, url):
        if index == -1:
            self.fs_video_frame.setHtml("<body style='background-color: #121212; margin: 0;'></body>")
            self.stacked_widget.setCurrentIndex(0)
        else:
            if url:
                play_url = url
                if "://" not in play_url: play_url = "http://" + play_url
                if not self.is_blackout:
                    self.fs_video_frame.load(QUrl(play_url))
            else:
                self.fs_video_frame.setHtml("<body style='background-color: #121212; margin: 0;'></body>")
                
            self.stacked_widget.setCurrentIndex(1)
            self.apply_fs_stretch()

    def close_fullscreen_manual(self):
        self.current_fs_index = -1
        self.sync_to_state_file()
        self.apply_fullscreen_internal(-1, "")

    def toggle_visibility(self):
        if self.isHidden():
            self.show()
            self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
            self.showFullScreen()
            QTimer.singleShot(500, self.remove_topmost)
        else:
            self.hide()

    def remove_topmost(self):
        was_hidden = self.isHidden()
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowStaysOnTopHint)
        if not was_hidden:
            self.showFullScreen()

    def apply_stylesheet(self):
        style = """
            QWidget {
                background-color: #000000;
                color: #FFFFFF;
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            }
            QWidget#GridContainer, QWidget#Container {
                background-color: #121212;
                border: 2px solid #389379;
            }
            QPushButton {
                background-color: #333333;
                color: #FFFFFF;
                border: none;
                border-radius: 0px;
                padding: 8px 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #444444;
            }
            QPushButton#QuitButton {
                background-color: #FF0000;
            }
            QPushButton#QuitButton:hover {
                background-color: #CC0000;
            }
            QPushButton#MaxButton {
                background-color: #389379;
                color: #121212;
                padding: 0px;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton#MaxButton:hover {
                background-color: #48a389;
            }
            QPushButton#Watermark {
                color: rgba(255, 255, 255, 0.2);
                font-size: 16px;
                font-weight: bold;
                background-color: transparent;
                border: none;
                padding: 0px;
            }
            QPushButton#Watermark:hover {
                color: #FF0000;
                background-color: transparent;
            }
            QComboBox {
                background-color: #333333;
                color: #FFFFFF;
                border: 1px solid #333333;
                border-radius: 0px;
                padding: 5px;
            }
            QComboBox::drop-down {
                border: none;
            }
            QSplitter::handle {
                background-color: #1E1E1E;
            }
            QSplitter::handle:horizontal {
                width: 8px;
            }
            QSplitter::handle:vertical {
                height: 8px;
            }
            QSplitter::handle:hover {
                background-color: #389379;
            }
            QLabel#OSDLabel {
                background-color: #000000;
                color: #389379;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 24px;
                font-weight: bold;
                padding: 15px 30px;
                border: 2px solid #389379;
            }
        """
        self.setStyleSheet(style)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainWindow()
    window.showFullScreen()
    sys.exit(app.exec_())