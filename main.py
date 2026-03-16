import sys
import asyncio
import threading
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QListWidget, QTextEdit, QSpinBox, QGroupBox,
    QLineEdit, QCheckBox, QGraphicsDropShadowEffect
)
from PyQt6.QtCore import QThread, pyqtSignal, QTimer, Qt, QPoint
from PyQt6.QtGui import QColor, QFont
from bleak import BleakScanner
from bleak.backends.device import BLEDevice


class FloatingHeartRateWindow(QWidget):
    """透明悬浮窗显示心率"""
    def __init__(self):
        super().__init__()
        self.drag_position = None
        self.init_ui()
        
    def init_ui(self):
        # 设置窗口无边框、透明、置顶
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |  # 无边框
            Qt.WindowType.WindowStaysOnTopHint |  # 置顶
            Qt.WindowType.Tool  # 不在任务栏显示
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # 透明背景
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        
        # 设置固定大小
        self.setFixedSize(180, 100)
        
        # 主布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 10, 15, 10)
        layout.setSpacing(5)
        
        # 标题标签
        self.title_label = QLabel("❤️ 实时心率")
        self.title_label.setStyleSheet("""
            color: #e74c3c;
            font-size: 14px;
            font-weight: bold;
            background: transparent;
        """)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        
        # 心率数值标签
        self.hr_label = QLabel("--")
        self.hr_label.setStyleSheet("""
            color: #e74c3c;
            font-size: 42px;
            font-weight: bold;
            background: transparent;
        """)
        self.hr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.hr_label)
        
        # BPM单位标签
        self.unit_label = QLabel("BPM")
        self.unit_label.setStyleSheet("""
            color: #c0392b;
            font-size: 12px;
            background: transparent;
        """)
        self.unit_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.unit_label)
        
        # 设置背景样式（半透明毛玻璃效果，使用CSS阴影避免API错误）
        self.setStyleSheet("""
            FloatingHeartRateWindow {
                background-color: rgba(255, 255, 255, 220);
                border-radius: 20px;
                border: 2px solid rgba(231, 76, 60, 180);
            }
        """)
        
    def update_heart_rate(self, hr: int):
        """更新心率显示"""
        self.hr_label.setText(str(hr))
        
    def reset(self):
        """重置为未连接状态"""
        self.hr_label.setText("--")
        
    def mousePressEvent(self, event):
        """鼠标按下时记录位置，用于拖动"""
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            
    def mouseMoveEvent(self, event):
        """鼠标移动时拖动窗口"""
        if event.buttons() == Qt.MouseButton.LeftButton and self.drag_position:
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()


class BLEWorker(QThread):
    """BLE扫描和连接工作线程"""
    device_found = pyqtSignal(str, str, list)  # name, address, service_uuids
    heart_rate_update = pyqtSignal(int)  # bpm
    log_message = pyqtSignal(str)
    connection_status = pyqtSignal(bool)
    reconnect_status = pyqtSignal(int, int)  # current_attempt, max_attempts

    def __init__(self):
        super().__init__()
        self.running = False
        self.target_device = None
        self.scanning = False
        self.auto_reconnect = False
        self.max_reconnect_attempts = 3
        self.reconnect_delay = 3  # 秒
        self.connect_timeout = 10  # 连接超时时间（秒）
        self.current_address = None
        self._reconnect_count = 0
        self._stop_reconnect = False

    def run(self):
        self.running = True
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self.main_loop())

    async def main_loop(self):
        """主事件循环"""
        while self.running:
            await asyncio.sleep(0.1)

    async def scan_devices(self, timeout=5.0):
        """扫描心率设备"""
        if self.scanning:
            return
        self.scanning = True
        
        self.log_message.emit(f"开始扫描心率设备...")
        
        def callback(device: BLEDevice, advertising_data):
            if device.name:
                # 获取广播数据中的服务UUID
                service_uuids = []
                if advertising_data:
                    service_uuids = list(advertising_data.service_uuids)
                
                # 只显示支持心率服务的设备
                has_hr_service = any(
                    uuid.lower().replace("-", "").startswith("0000180d")
                    for uuid in service_uuids
                )
                if not has_hr_service:
                    return  # 跳过非心率设备
                
                self.device_found.emit(device.name, device.address, service_uuids)
        
        scanner = BleakScanner(callback)
        await scanner.start()
        await asyncio.sleep(timeout)
        await scanner.stop()
        self.scanning = False
        self.log_message.emit("扫描完成")

    async def connect_and_monitor(self, address: str):
        """连接设备并监听心率数据（支持自动重连）"""
        from bleak import BleakClient
        
        HEART_RATE_SERVICE = "0000180d-0000-1000-8000-00805f9b34fb"
        HEART_RATE_CHAR = "00002a37-0000-1000-8000-00805f9b34fb"
        
        self.current_address = address
        self._reconnect_count = 0
        self._stop_reconnect = False
        
        while True:
            if self._stop_reconnect:
                break
                
            self.log_message.emit(f"正在连接 {address}...")
            
            try:
                async with BleakClient(address, timeout=self.connect_timeout) as client:
                    self._reconnect_count = 0  # 重置重连计数
                    self.reconnect_status.emit(0, self.max_reconnect_attempts)
                    self.connection_status.emit(True)
                    self.log_message.emit("已连接！正在监听心率...")
                    
                    def notification_handler(sender, data):
                        # 心率数据格式解析
                        flags = data[0]
                        hr_format = flags & 0x01
                        if hr_format == 0:
                            hr = data[1]  # 8-bit心率
                        else:
                            hr = int.from_bytes(data[1:3], byteorder='little')  # 16-bit心率
                        self.heart_rate_update.emit(hr)
                    
                    await client.start_notify(HEART_RATE_CHAR, notification_handler)
                    
                    while self.running and client.is_connected and not self._stop_reconnect:
                        await asyncio.sleep(1)
                    
                    await client.stop_notify(HEART_RATE_CHAR)
                    
                # 连接断开
                self.connection_status.emit(False)
                
                # 检查是否需要重连
                if not self.auto_reconnect or self._stop_reconnect:
                    self.log_message.emit("已断开连接")
                    break
                    
                # 尝试重连
                self._reconnect_count += 1
                if self._reconnect_count > self.max_reconnect_attempts:
                    self.log_message.emit(f"重连失败，已达到最大尝试次数 ({self.max_reconnect_attempts})")
                    break
                    
                self.reconnect_status.emit(self._reconnect_count, self.max_reconnect_attempts)
                self.log_message.emit(f"连接断开，{self.reconnect_delay}秒后进行第{self._reconnect_count}次重连...")
                await asyncio.sleep(self.reconnect_delay)
                
            except Exception as e:
                self.log_message.emit(f"连接错误: {e}")
                self.connection_status.emit(False)
                
                # 检查是否需要重连
                if not self.auto_reconnect or self._stop_reconnect:
                    break
                    
                self._reconnect_count += 1
                if self._reconnect_count > self.max_reconnect_attempts:
                    self.log_message.emit(f"重连失败，已达到最大尝试次数 ({self.max_reconnect_attempts})")
                    break
                    
                self.reconnect_status.emit(self._reconnect_count, self.max_reconnect_attempts)
                self.log_message.emit(f"{self.reconnect_delay}秒后进行第{self._reconnect_count}次重连...")
                await asyncio.sleep(self.reconnect_delay)
        
        self.current_address = None
        self._reconnect_count = 0
        self.reconnect_status.emit(0, self.max_reconnect_attempts)
        self.connection_status.emit(False)

    def start_scan(self, timeout=5.0):
        """启动扫描"""
        asyncio.create_task(self.scan_devices(timeout))

    def connect_to_device(self, address: str):
        """连接到指定设备"""
        asyncio.create_task(self.connect_and_monitor(address))

    def stop(self):
        self._stop_reconnect = True
        self.running = False
        self.wait()
    
    def stop_reconnect(self):
        """停止重连尝试"""
        self._stop_reconnect = True
        self.log_message.emit("已取消自动重连")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("智能手表心率监测")
        self.setGeometry(100, 100, 450, 500)
        
        # 在主线程创建 asyncio 事件循环
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        
        # 启动后台线程运行事件循环
        self.loop_thread = threading.Thread(target=self.run_loop, daemon=True)
        self.loop_thread.start()
        
        self.worker = BLEWorker()
        self.all_devices = []  # 存储扫描到的所有设备
        
        # 创建悬浮窗（初始隐藏）
        self.floating_window = FloatingHeartRateWindow()
        self.floating_window.hide()
        
        self.setup_ui()
        self.connect_signals()
        self.worker.start()
        
        # 心率历史
        self.heart_rate_history = []
        
        # 定时器更新 asyncio 任务
        self.timer = QTimer()
        self.timer.timeout.connect(self.process_async_tasks)
        self.timer.start(50)

    def run_loop(self):
        """在后台线程运行 asyncio 事件循环"""
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # === 心率显示区域 ===
        hr_group = QGroupBox("实时心率")
        hr_layout = QVBoxLayout(hr_group)
        self.hr_label = QLabel("-- BPM")
        self.hr_label.setStyleSheet("""
            font-size: 72px;
            font-weight: bold;
            color: #e74c3c;
            text-align: center;
        """)
        self.hr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hr_layout.addWidget(self.hr_label)
        layout.addWidget(hr_group)

        # === 设备扫描区域 ===
        device_group = QGroupBox("设备列表")
        device_layout = QVBoxLayout(device_group)
        
        scan_layout = QHBoxLayout()
        self.scan_btn = QPushButton("🔍 扫描心率设备")
        self.scan_time_spin = QSpinBox()
        self.scan_time_spin.setRange(3, 30)
        self.scan_time_spin.setValue(5)
        self.scan_time_spin.setSuffix(" 秒")
        scan_layout.addWidget(self.scan_btn)
        scan_layout.addWidget(QLabel("扫描时长:"))
        scan_layout.addWidget(self.scan_time_spin)
        scan_layout.addStretch()
        device_layout.addLayout(scan_layout)
        
        # 设备名称过滤
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("名称过滤:"))
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("输入关键词过滤设备（如：Watch、Band、HR）")
        self.filter_input.textChanged.connect(self.apply_filter)
        filter_layout.addWidget(self.filter_input)
        device_layout.addLayout(filter_layout)
        
        self.device_list = QListWidget()
        device_layout.addWidget(self.device_list)
        
        # 自动重连设置
        reconnect_layout = QHBoxLayout()
        self.auto_reconnect_check = QCheckBox("自动重连")
        self.auto_reconnect_check.setChecked(True)
        self.auto_reconnect_check.setToolTip("连接断开后自动尝试重连")
        self.reconnect_attempts_spin = QSpinBox()
        self.reconnect_attempts_spin.setRange(1, 10)
        self.reconnect_attempts_spin.setValue(3)
        self.reconnect_attempts_spin.setSuffix(" 次")
        self.reconnect_attempts_spin.setToolTip("最大重连次数")
        self.reconnect_delay_spin = QSpinBox()
        self.reconnect_delay_spin.setRange(1, 30)
        self.reconnect_delay_spin.setValue(3)
        self.reconnect_delay_spin.setSuffix(" 秒")
        self.reconnect_delay_spin.setToolTip("重连间隔")
        self.reconnect_status_label = QLabel("")
        reconnect_layout.addWidget(self.auto_reconnect_check)
        reconnect_layout.addWidget(QLabel("次数:"))
        reconnect_layout.addWidget(self.reconnect_attempts_spin)
        reconnect_layout.addWidget(QLabel("间隔:"))
        reconnect_layout.addWidget(self.reconnect_delay_spin)
        reconnect_layout.addWidget(self.reconnect_status_label)
        reconnect_layout.addStretch()
        device_layout.addLayout(reconnect_layout)
        
        # 连接超时设置
        timeout_layout = QHBoxLayout()
        self.connect_timeout_spin = QSpinBox()
        self.connect_timeout_spin.setRange(3, 60)
        self.connect_timeout_spin.setValue(10)
        self.connect_timeout_spin.setSuffix(" 秒")
        self.connect_timeout_spin.setToolTip("单次连接尝试的超时时间")
        timeout_layout.addWidget(QLabel("连接超时:"))
        timeout_layout.addWidget(self.connect_timeout_spin)
        timeout_layout.addStretch()
        device_layout.addLayout(timeout_layout)
        
        # 悬浮窗设置
        floating_layout = QHBoxLayout()
        self.show_floating_check = QCheckBox("显示悬浮窗")
        self.show_floating_check.setChecked(True)
        self.show_floating_check.setToolTip("连接成功后显示透明悬浮窗，可拖动位置")
        self.show_floating_check.stateChanged.connect(self.toggle_floating_window)
        floating_layout.addWidget(self.show_floating_check)
        floating_layout.addWidget(QLabel("（可拖动位置）"))
        floating_layout.addStretch()
        device_layout.addLayout(floating_layout)
        
        # 连接/断开按钮并排
        btn_layout = QHBoxLayout()
        self.connect_btn = QPushButton("🔗 连接选中设备")
        self.connect_btn.setEnabled(False)
        self.disconnect_btn = QPushButton("❌ 断开连接")
        self.disconnect_btn.setEnabled(False)
        btn_layout.addWidget(self.connect_btn)
        btn_layout.addWidget(self.disconnect_btn)
        device_layout.addLayout(btn_layout)
        
        layout.addWidget(device_group)

        # === 日志区域 ===
        log_group = QGroupBox("日志")
        log_layout = QVBoxLayout(log_group)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(120)
        log_layout.addWidget(self.log_text)
        layout.addWidget(log_group)

        # 状态栏
        self.status_label = QLabel("就绪")
        layout.addWidget(self.status_label)

    def connect_signals(self):
        self.worker.device_found.connect(self.on_device_found)
        self.worker.heart_rate_update.connect(self.on_heart_rate_update)
        self.worker.log_message.connect(self.log)
        self.worker.connection_status.connect(self.on_connection_status)
        self.worker.reconnect_status.connect(self.on_reconnect_status)
        
        self.scan_btn.clicked.connect(self.start_scan)
        self.connect_btn.clicked.connect(self.connect_device)
        self.disconnect_btn.clicked.connect(self.disconnect_device)
        self.device_list.itemClicked.connect(lambda: self.connect_btn.setEnabled(True))
        
        # 重连设置变化时更新worker
        self.auto_reconnect_check.stateChanged.connect(self.update_reconnect_settings)
        self.reconnect_attempts_spin.valueChanged.connect(self.update_reconnect_settings)
        self.reconnect_delay_spin.valueChanged.connect(self.update_reconnect_settings)
        self.connect_timeout_spin.valueChanged.connect(self.update_reconnect_settings)

    def process_async_tasks(self):
        """处理异步任务队列"""
        # 让 asyncio 处理待执行的任务
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._dummy(), self.loop)

    async def _dummy(self):
        """空协程，用于触发事件循环处理其他任务"""
        pass

    def start_scan(self):
        self.device_list.clear()
        self.all_devices = []  # 存储所有扫描到的设备
        self.connect_btn.setEnabled(False)
        # 使用线程安全的方式提交扫描任务（默认只扫描心率设备）
        future = asyncio.run_coroutine_threadsafe(
            self.worker.scan_devices(self.scan_time_spin.value()), 
            self.loop
        )

    def connect_device(self):
        item = self.device_list.currentItem()
        if item:
            address = item.data(1)  # 获取地址
            # 设置重连参数
            self.worker.auto_reconnect = self.auto_reconnect_check.isChecked()
            self.worker.max_reconnect_attempts = self.reconnect_attempts_spin.value()
            self.worker.reconnect_delay = self.reconnect_delay_spin.value()
            self.worker.connect_timeout = self.connect_timeout_spin.value()
            self.worker._stop_reconnect = False
            future = asyncio.run_coroutine_threadsafe(
                self.worker.connect_and_monitor(address), 
                self.loop
            )

    def disconnect_device(self):
        """断开当前连接"""
        self.log("正在断开连接...")
        self.worker.running = False
        # 重新启动worker以重置连接状态
        self.worker.stop()
        self.worker = BLEWorker()
        self.worker.device_found.connect(self.on_device_found)
        self.worker.heart_rate_update.connect(self.on_heart_rate_update)
        self.worker.log_message.connect(self.log)
        self.worker.connection_status.connect(self.on_connection_status)
        self.worker.start()
        self.on_connection_status(False)
        self.log("已断开连接")

    def on_device_found(self, name: str, address: str, service_uuids: list):
        # 检查是否已存在
        for i in range(self.device_list.count()):
            if self.device_list.item(i).data(1) == address:
                return
        
        # 存储设备信息
        device_info = {
            'name': name,
            'address': address,
            'service_uuids': service_uuids
        }
        self.all_devices.append(device_info)
        
        # 应用过滤器
        self._add_device_to_list(device_info)

    def _add_device_to_list(self, device_info: dict):
        """根据当前过滤器将设备添加到列表"""
        name = device_info['name']
        address = device_info['address']
        filter_text = self.filter_input.text().lower()
        
        # 名称过滤
        if filter_text and filter_text not in name.lower():
            return
        
        # 检查是否已显示
        for i in range(self.device_list.count()):
            if self.device_list.item(i).data(1) == address:
                return
        
        # 添加到列表
        hr_indicator = "❤️ " if any("180d" in uuid.lower() for uuid in device_info['service_uuids']) else ""
        item_text = f"{hr_indicator}{name} ({address})"
        self.device_list.addItem(item_text)
        self.device_list.item(self.device_list.count() - 1).setData(1, address)

    def apply_filter(self):
        """应用过滤器重新显示设备列表"""
        self.device_list.clear()
        for device_info in self.all_devices:
            self._add_device_to_list(device_info)

    def on_heart_rate_update(self, hr: int):
        self.hr_label.setText(f"{hr} BPM")
        # 同步更新悬浮窗
        if self.floating_window.isVisible():
            self.floating_window.update_heart_rate(hr)
        self.heart_rate_history.append(hr)
        if len(self.heart_rate_history) > 100:
            self.heart_rate_history.pop(0)

    def on_connection_status(self, connected: bool):
        if connected:
            self.status_label.setText("状态: 🟢 已连接")
            self.status_label.setStyleSheet("color: green;")
            self.connect_btn.setEnabled(False)
            self.disconnect_btn.setEnabled(True)
            self.reconnect_status_label.setText("")
            # 连接成功后显示悬浮窗
            if self.show_floating_check.isChecked():
                self.floating_window.show()
                # 将悬浮窗位置设置在屏幕右上角
                screen = QApplication.primaryScreen().geometry()
                self.floating_window.move(screen.width() - 200, 50)
        else:
            self.status_label.setText("状态: 🔴 未连接")
            self.status_label.setStyleSheet("color: red;")
            self.connect_btn.setEnabled(self.device_list.currentItem() is not None)
            self.disconnect_btn.setEnabled(False)
            # 断开连接后恢复心率显示为初始状态
            self.hr_label.setText("-- BPM")
            self.heart_rate_history.clear()
            # 隐藏悬浮窗并重置
            self.floating_window.reset()
            self.floating_window.hide()

    def on_reconnect_status(self, current: int, max_attempts: int):
        """更新重连状态显示"""
        if current > 0:
            self.reconnect_status_label.setText(f"(重连 {current}/{max_attempts})")
            self.reconnect_status_label.setStyleSheet("color: orange;")
        else:
            self.reconnect_status_label.setText("")

    def update_reconnect_settings(self):
        """更新重连设置到worker"""
        self.worker.auto_reconnect = self.auto_reconnect_check.isChecked()
        self.worker.max_reconnect_attempts = self.reconnect_attempts_spin.value()
        self.worker.reconnect_delay = self.reconnect_delay_spin.value()
        self.worker.connect_timeout = self.connect_timeout_spin.value()

    def toggle_floating_window(self, state):
        """切换悬浮窗显示/隐藏"""
        if state == Qt.CheckState.Checked.value:
            # 如果当前已连接，立即显示悬浮窗
            if self.disconnect_btn.isEnabled():  # 连接中
                self.floating_window.show()
        else:
            self.floating_window.hide()

    def log(self, message: str):
        self.log_text.append(message)

    def closeEvent(self, event):
        # 关闭悬浮窗
        if self.floating_window:
            self.floating_window.close()
        self.worker.stop()
        # 关闭事件循环
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        event.accept()


if __name__ == "__main__":
    # 设置高DPI支持
    if hasattr(Qt.ApplicationAttribute, 'AA_EnableHighDpiScaling'):
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling)
    
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
