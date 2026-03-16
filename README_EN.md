[中文文档](./README.md)

# Smart Watch Heart Rate Monitor

A heart rate monitoring tool for smart watches, built with PyQt6 and Bleak.

## Features

- 📡 **BLE Connection**: Scan and connect to heart rate broadcasting devices
- ❤️ **Real-time HR**: Display heart rate in main window and floating window
- 🔄 **Auto Reconnect**: Automatically retry connection when disconnected
- 🪟 **Floating Window**: Transparent always-on-top display, draggable
- 📝 **Error Logging**: Auto-save crash logs to file

## Requirements

- Python 3.10+
- Windows 10/11
- Bluetooth 4.0+

## Quick Start

```bash
# Install dependencies
uv sync

# Run the application
uv run main.py
```

## Build EXE

```bash
uv run pyinstaller --onefile --windowed --name HeartRateMonitor main.py
```

## Usage

1. Click "🔍 Scan HR Devices" to search nearby devices
2. Select a device and click "🔗 Connect"
3. Floating window appears automatically on connection
4. Drag the floating window to any position

## Log Files

Crash logs are saved to `logs/error_YYYYMMDD_HHMMSS.log`
