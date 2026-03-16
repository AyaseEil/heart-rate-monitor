[English](./README_EN.md)

# 智能手表心率监测

基于 PyQt6 和 Bleak 的智能手表心率监测工具。

## 功能特性

- 📡 **BLE 连接**：扫描并连接支持心率广播的智能手表
- ❤️ **实时心率**：主窗口和悬浮窗同步显示心率数据
- 🔄 **自动重连**：连接断开后自动尝试重连
- 🪟 **悬浮窗**：透明悬浮窗置顶显示，支持拖动
- 📝 **日志记录**：异常自动保存到日志文件

## 运行环境

- Python 3.10+
- Windows 10/11
- 蓝牙 4.0+

## 快速开始

```bash
# 安装依赖
uv sync

# 运行程序
uv run main.py
```

## 打包成 EXE

```bash
uv run pyinstaller --onefile --windowed --name HeartRateMonitor main.py
```

## 使用说明

1. 点击「🔍 扫描心率设备」搜索附近设备
2. 选择设备后点击「🔗 连接选中设备」
3. 连接成功后悬浮窗自动显示
4. 可拖动悬浮窗到任意位置

## 日志文件

崩溃日志保存在 `logs/error_YYYYMMDD_HHMMSS.log`
