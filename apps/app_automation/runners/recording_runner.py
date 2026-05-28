# -*- coding: utf-8 -*-
"""
录制执行器 - 通过 ADB 捕获设备触摸事件，转换为 UiFlow 步骤
v1.1.0 录制回放核心引擎
"""
import os
import re
import time
import json
import base64
import shutil
import threading
import logging
import subprocess
import platform
from typing import Any, Dict, List, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# ---- 事件数据结构 ----


@dataclass
class TouchEvent:
    """单次触摸事件"""
    timestamp: float = 0
    action: str = ''           # 'down' | 'move' | 'up'
    x: int = 0
    y: int = 0
    tracking_id: int = -1


@dataclass
class Gesture:
    """手势：从一连串 TouchEvent 中识别出的动作"""
    gesture_type: str = ''     # 'tap' | 'long_press' | 'swipe' | 'double_tap' | 'input'
    start_x: int = 0
    start_y: int = 0
    end_x: int = 0
    end_y: int = 0
    duration: float = 0
    steps: List[Dict[str, Any]] = field(default_factory=list)
    screenshot_base64: Optional[str] = None


class RecordingRunner:
    """
    录制引擎：
    1. 通过 ADB getevent 捕获设备触摸事件
    2. 解析原始事件 → Gesture
    3. Gesture → UiFlow 兼容步骤
    4. 期间周期截图推送给前端做设备镜像
    """

    # 手势识别阈值
    TAP_MAX_DURATION = 0.3       # 点击最长 300ms
    LONG_PRESS_MIN_DURATION = 0.5  # 长按最短 500ms
    MOVE_THRESHOLD = 20          # 像素移动阈值（超过视为滑动）
    DOUBLE_TAP_MAX_INTERVAL = 0.4  # 双击最大间隔 400ms

    def __init__(self, device_id: str, adb_path: str = 'adb'):
        self.device_id = device_id
        self.adb_path = adb_path
        self._running = False
        self._process: Optional[subprocess.Popen] = None
        self._read_thread: Optional[threading.Thread] = None
        self._screenshot_thread: Optional[threading.Thread] = None

        # 事件缓冲
        self._events: List[TouchEvent] = []
        self._event_lock = threading.Lock()

        # 已识别的手势
        self._gestures: List[Gesture] = []
        self._gesture_lock = threading.Lock()

        # 上一步截图
        self._last_screenshot: Dict[str, Any] = {}

        # 当前触摸状态
        self._current_tracking_id: Optional[int] = None
        self._touch_start_time: float = 0
        self._touch_start_x: int = 0
        self._touch_start_y: int = 0
        self._has_moved: bool = False
        self._last_x: int = 0
        self._last_y: int = 0

        # 双击跟踪
        self._last_gesture: Optional[Gesture] = None

        # 回调
        self._screenshot_callback: Optional[Callable] = None
        self._step_callback: Optional[Callable] = None

        # 设备分辨率缓存
        self._resolution: tuple = (0, 0)

        # 跨平台配置
        self._subprocess_kwargs = {}
        if platform.system() == 'Windows':
            self._subprocess_kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

        logger.info(f"RecordingRunner 初始化: device={device_id}")

    # ========== 公共 API ==========

    def start(
        self,
        screenshot_callback: Optional[Callable[[Dict], None]] = None,
        step_callback: Optional[Callable[[Dict], None]] = None,
    ):
        """开始录制"""
        if self._running:
            raise RuntimeError("录制已在运行中")

        self._screenshot_callback = screenshot_callback
        self._step_callback = step_callback

        # 获取设备分辨率
        self._resolution = self._get_device_resolution()
        logger.info(f"设备分辨率: {self._resolution}")

        # 清空缓冲区
        with self._event_lock:
            self._events.clear()
        with self._gesture_lock:
            self._gestures.clear()
        self._last_gesture = None

        self._running = True

        # 启动事件捕获线程
        self._read_thread = threading.Thread(target=self._event_loop, daemon=True)
        self._read_thread.start()

        # 启动截图线程
        self._screenshot_thread = threading.Thread(target=self._screenshot_loop, daemon=True)
        self._screenshot_thread.start()

        logger.info(f"录制已开始: device={self.device_id}")

    def stop(self) -> List[Dict[str, Any]]:
        """停止录制，返回 ui_flow 步骤列表"""
        self._running = False

        # 等待线程结束
        if self._read_thread and self._read_thread.is_alive():
            self._read_thread.join(timeout=3)
        if self._screenshot_thread and self._screenshot_thread.is_alive():
            self._screenshot_thread.join(timeout=3)

        # 终止 ADB 进程
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()

        # 处理剩余事件
        self._flush_remaining_events()

        # 合并连续双击
        with self._gesture_lock:
            gestures = list(self._gestures)

        steps = self._gestures_to_steps(gestures)
        logger.info(f"录制已停止，共 {len(steps)} 个步骤")
        return steps

    def capture_screenshot(self) -> Dict[str, Any]:
        """截取当前屏幕，返回 {base64, width, height, timestamp}"""
        try:
            return self._do_capture_screenshot()
        except Exception as e:
            logger.error(f"截图失败: {e}")
            return {}

    # ========== ADB 事件捕获 ==========

    def _event_loop(self):
        """后台线程：持续读取 ADB getevent 输出"""
        cmd = [self.adb_path, '-s', self.device_id, 'shell', 'getevent', '-lt']
        try:
            self._process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                **self._subprocess_kwargs
            )
        except Exception as e:
            logger.error(f"启动 getevent 失败: {e}")
            self._running = False
            return

        reader = self._process.stdout
        event_buffer: List[str] = []
        syn_time = 0

        for line in reader:
            if not self._running:
                break

            line = line.strip()
            if not line:
                continue

            # getevent -lt 格式: [  timestamp] /dev/input/eventX: type code value
            # 收集事件直到遇到 SYN_REPORT
            event_buffer.append(line)

            if 'SYN_REPORT' in line:
                self._parse_event_buffer(event_buffer)
                event_buffer = []

        logger.info("getevent 读取线程结束")

    def _parse_event_buffer(self, lines: List[str]):
        """解析一组事件行，提取触摸坐标"""
        x = None
        y = None
        tracking_id = None
        timestamp = 0

        for line in lines:
            # 提取时间戳
            ts_match = re.search(r'\[\s*([\d.]+)\]', line)
            if ts_match:
                timestamp = float(ts_match.group(1))

            # ABS_MT_TRACKING_ID  → 触摸开始/结束
            if 'ABS_MT_TRACKING_ID' in line:
                val_match = re.search(r'([0-9a-fA-F]+)\s*$', line)
                if val_match:
                    tid = int(val_match.group(1), 16)
                    # 0xffffffff → -1 (触摸结束)
                    if tid >= 0x7fffffff:
                        tracking_id = -1
                    else:
                        tracking_id = tid

            # ABS_MT_POSITION_X
            if 'ABS_MT_POSITION_X' in line:
                val_match = re.search(r'([0-9a-fA-F]+)\s*$', line)
                if val_match:
                    x = int(val_match.group(1), 16)

            # ABS_MT_POSITION_Y
            if 'ABS_MT_POSITION_Y' in line:
                val_match = re.search(r'([0-9a-fA-F]+)\s*$', line)
                if val_match:
                    y = int(val_match.group(1), 16)

        if x is None or y is None:
            return

        # 确定动作类型
        if tracking_id is not None and tracking_id != -1:
            # 触摸开始
            if self._current_tracking_id is None:
                action = 'down'
                self._current_tracking_id = tracking_id
                self._touch_start_time = time.time()
                self._touch_start_x = x
                self._touch_start_y = y
                self._has_moved = False
                self._last_x = x
                self._last_y = y
            else:
                # 触摸移动
                dx = abs(x - self._last_x)
                dy = abs(y - self._last_y)
                if dx > 2 or dy > 2:
                    self._has_moved = True
                action = 'move'
                self._last_x = x
                self._last_y = y
        elif tracking_id == -1:
            # 触摸结束
            action = 'up'
            self._current_tracking_id = None

            # 识别手势
            self._recognize_gesture(x, y)
        else:
            action = 'unknown'

        # 记录事件
        evt = TouchEvent(
            timestamp=timestamp,
            action=action,
            x=x, y=y,
            tracking_id=self._current_tracking_id or -1
        )
        with self._event_lock:
            self._events.append(evt)

    # ========== 手势识别 ==========

    def _recognize_gesture(self, end_x: int, end_y: int):
        """根据触摸起点/终点/时长 识别手势"""
        duration = time.time() - self._touch_start_time
        dx = abs(end_x - self._touch_start_x)
        dy = abs(end_y - self._touch_start_y)
        moved = self._has_moved or dx > self.MOVE_THRESHOLD or dy > self.MOVE_THRESHOLD

        gesture = Gesture(
            start_x=self._touch_start_x,
            start_y=self._touch_start_y,
            end_x=end_x,
            end_y=end_y,
            duration=round(duration, 3),
        )

        if moved:
            # 滑动
            gesture.gesture_type = 'swipe'
        elif duration >= self.LONG_PRESS_MIN_DURATION:
            # 长按
            gesture.gesture_type = 'long_press'
        else:
            # 点击：检查是否为双击
            gesture.gesture_type = 'tap'

            if self._last_gesture and self._last_gesture.gesture_type == 'tap':
                interval = time.time() - self._touch_start_time
                px_dist = max(
                    abs(gesture.start_x - self._last_gesture.start_x),
                    abs(gesture.start_y - self._last_gesture.start_y)
                )
                if interval < self.DOUBLE_TAP_MAX_INTERVAL and px_dist < 50:
                    # 双击
                    gesture.gesture_type = 'double_tap'

        # 截图
        screenshot = self._do_capture_screenshot()
        gesture.screenshot_base64 = screenshot.get('base64', '')

        with self._gesture_lock:
            self._gestures.append(gesture)

        self._last_gesture = gesture

        # 回调通知前端
        if self._step_callback:
            step_preview = self._gesture_to_step_preview(gesture)
            if step_preview:
                self._step_callback(step_preview)

        logger.debug(
            f"识别手势: type={gesture.gesture_type}, "
            f"start=({gesture.start_x},{gesture.start_y}), "
            f"end=({gesture.end_x},{gesture.end_y}), "
            f"duration={gesture.duration}s"
        )

    def _flush_remaining_events(self):
        """处理缓冲区中未完成的触摸事件"""
        if self._current_tracking_id is not None:
            gesture = Gesture(
                gesture_type='tap',
                start_x=self._touch_start_x,
                start_y=self._touch_start_y,
                end_x=self._last_x,
                end_y=self._last_y,
                duration=round(time.time() - self._touch_start_time, 3),
            )
            with self._gesture_lock:
                self._gestures.append(gesture)

    # ========== 手势 → UiFlow 步骤 转换 ==========

    def _gestures_to_steps(self, gestures: List[Gesture]) -> List[Dict[str, Any]]:
        """将所有手势转换为 UiFlow 兼容的步骤列表"""
        steps = []
        i = 0
        while i < len(gestures):
            g = gestures[i]

            if g.gesture_type == 'double_tap':
                # 双击：基于相邻两次点击生成一个双击步骤
                if i + 1 < len(gestures) and gestures[i + 1].gesture_type == 'tap':
                    step = self._make_step(
                        action_type='double_click',
                        gesture=g,
                        name=f'双击 ({g.start_x},{g.start_y})'
                    )
                    steps.append(step)
                    i += 2
                    continue
                else:
                    # 降级为单击
                    step = self._make_step('click', g, f'点击 ({g.start_x},{g.start_y})')
                    steps.append(step)
                    i += 1
                    continue

            elif g.gesture_type == 'tap':
                step = self._make_step('click', g, f'点击 ({g.start_x},{g.start_y})')
                steps.append(step)

            elif g.gesture_type == 'long_press':
                step = self._make_step('long_press', g, f'长按 ({g.start_x},{g.start_y})')
                step['config']['duration'] = g.duration
                steps.append(step)

            elif g.gesture_type == 'swipe':
                step = self._make_step('swipe', g,
                    f'滑动 ({g.start_x},{g.start_y})→({g.end_x},{g.end_y})')
                step['config']['start'] = [g.start_x, g.start_y]
                step['config']['end'] = [g.end_x, g.end_y]
                step['config']['duration'] = g.duration
                steps.append(step)

            i += 1

        return steps

    def _make_step(
        self, action_type: str, gesture: Gesture, name: str = ''
    ) -> Dict[str, Any]:
        """构造一个 UiFlow 兼容的步骤"""
        return {
            'type': action_type,
            'name': name,
            'config': {
                'selector_type': 'pos',
                'selector': f'{gesture.start_x},{gesture.start_y}',
            },
            'screenshot': gesture.screenshot_base64 or '',
        }

    def _gesture_to_step_preview(self, gesture: Gesture) -> Optional[Dict[str, Any]]:
        """生成步骤预览（用于实时推送给前端）"""
        step = self._make_step(
            gesture.gesture_type,
            gesture,
            f'{self._get_gesture_display_name(gesture.gesture_type)} ({gesture.start_x},{gesture.start_y})'
        )
        return step

    @staticmethod
    def _get_gesture_display_name(gesture_type: str) -> str:
        names = {
            'tap': '点击',
            'swipe': '滑动',
            'long_press': '长按',
            'double_tap': '双击',
        }
        return names.get(gesture_type, gesture_type)

    # ========== 截图 ==========

    def _screenshot_loop(self):
        """后台线程：周期截图推送"""
        interval = 0.5  # 500ms
        while self._running:
            time.sleep(interval)
            if not self._running:
                break
            try:
                result = self._do_capture_screenshot()
                if result and self._screenshot_callback:
                    self._screenshot_callback(result)
                self._last_screenshot = result
            except Exception as e:
                logger.debug(f"截图推送失败: {e}")

    def _do_capture_screenshot(self) -> Dict[str, Any]:
        """执行一次截图并返回 base64 + 尺寸信息"""
        # 使用 ADB screencap → base64
        try:
            result = subprocess.run(
                [self.adb_path, '-s', self.device_id, 'shell', 'screencap', '-p'],
                capture_output=True,
                timeout=5,
                **self._subprocess_kwargs
            )
            if result.returncode != 0:
                logger.warning(f"ADB screencap 失败: {result.stderr}")
                return {}

            raw_data = result.stdout
            # 转换为 base64
            b64 = base64.b64encode(raw_data).decode('utf-8')
            return {
                'base64': b64,
                'width': self._resolution[0],
                'height': self._resolution[1],
                'timestamp': time.time(),
            }
        except subprocess.TimeoutExpired:
            logger.warning("截图超时")
            return {}
        except Exception as e:
            logger.error(f"截图异常: {e}")
            return {}

    # ========== 设备信息 ==========

    def _get_device_resolution(self) -> tuple:
        """获取设备屏幕分辨率"""
        try:
            result = subprocess.run(
                [self.adb_path, '-s', self.device_id, 'shell', 'wm', 'size'],
                capture_output=True,
                text=True,
                timeout=5,
                **self._subprocess_kwargs
            )
            output = result.stdout.strip()
            # 格式: Physical size: 1080x2400
            match = re.search(r'(\d+)\s*x\s*(\d+)', output)
            if match:
                return (int(match.group(1)), int(match.group(2)))
        except Exception as e:
            logger.warning(f"获取分辨率失败: {e}")
        return (1080, 2400)  # 默认值

    # ========== WebSocket 录制进度推送（预留） ==========

    def get_recording_state(self) -> Dict[str, Any]:
        """获取当前录制状态"""
        with self._gesture_lock:
            gesture_count = len(self._gestures)

        return {
            'running': self._running,
            'device_id': self.device_id,
            'gesture_count': gesture_count,
            'resolution': self._resolution,
            'last_screenshot': self._last_screenshot,
        }
