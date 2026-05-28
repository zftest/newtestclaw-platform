# -*- coding: utf-8 -*-
"""
录制回放 API Views - v1.1.0
"""
import logging
import threading
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone

from ..models import AppRecording, AppDevice, AppTestCase
from ..serializers import (
    AppRecordingSerializer,
    AppRecordingCreateSerializer,
    AppRecordingImportSerializer,
)
from ..runners.recording_runner import RecordingRunner
from ..managers.device_manager import DeviceManager

logger = logging.getLogger(__name__)

# 全局录制会话池 {recording_id: RecordingRunner}
_recording_sessions: dict = {}


class AppRecordingViewSet(viewsets.ModelViewSet):
    """录制会话 ViewSet"""

    queryset = AppRecording.objects.all()
    serializer_class = AppRecordingSerializer

    def get_serializer_class(self):
        if self.action == 'create':
            return AppRecordingCreateSerializer
        return AppRecordingSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        # 支持按项目和状态筛选
        project_id = self.request.query_params.get('project')
        status_filter = self.request.query_params.get('status')
        if project_id:
            qs = qs.filter(project_id=project_id)
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs.select_related('device', 'project', 'app_package', 'created_by')

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    # ========== 录制控制 ==========

    @action(detail=True, methods=['post'], url_path='start')
    def start_recording(self, request, pk=None):
        """开始录制"""
        recording = self.get_object()

        if recording.status not in ('pending', 'stopped'):
            return Response(
                {'error': f'当前状态（{recording.get_status_display()}）无法开始录制，请创建新的录制会话'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 将状态更新为录制中
        recording.status = 'recording'
        recording.save(update_fields=['status'])

        if not recording.device:
            return Response(
                {'error': '未关联录制设备'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        device = recording.device
        if device.status != 'locked' and device.status != 'available':
            # 尝试锁定设备
            try:
                device.lock(request.user)
            except Exception as e:
                return Response(
                    {'error': f'无法锁定设备: {str(e)}'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # 获取 ADB 路径
        from ..models import AppTestConfig
        config = AppTestConfig.objects.first()
        adb_path = config.adb_path if config else 'adb'

        # 创建录制引擎
        runner = RecordingRunner(device_id=device.device_id, adb_path=adb_path)

        # 获取设备分辨率
        resolution = runner._get_device_resolution()
        recording.device_resolution = {
            'width': resolution[0],
            'height': resolution[1],
        }
        recording.started_at = timezone.now()
        recording.save()

        # 启动录制
        try:
            runner.start(
                step_callback=lambda step: self._on_step_captured(recording, step),
            )
            _recording_sessions[recording.id] = runner
        except Exception as e:
            logger.error(f"启动录制失败: {e}")
            device.unlock()
            raise

        return Response({
            'message': '录制已开始',
            'recording_id': recording.id,
            'resolution': resolution,
        })

    @action(detail=True, methods=['post'], url_path='stop')
    def stop_recording(self, request, pk=None):
        """停止录制"""
        recording = self.get_object()

        if recording.status != 'recording':
            return Response(
                {'error': '录制未在进行中，无法停止'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        runner = _recording_sessions.pop(recording.id, None)
        if not runner:
            return Response(
                {'error': '未找到运行中的录制会话'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            steps = runner.stop()
            recording.steps = steps
            recording.stop()

            # 释放设备
            if recording.device:
                recording.device.unlock()
        except Exception as e:
            logger.error(f"停止录制失败: {e}")
            recording.status = 'failed'
            recording.save()
            if recording.device:
                recording.device.unlock()
            raise

        serializer = self.get_serializer(recording)
        return Response({
            'message': '录制已停止',
            'recording': serializer.data,
            'step_count': len(steps),
        })

    @action(detail=True, methods=['get'], url_path='screenshot')
    def get_screenshot(self, request, pk=None):
        """获取设备实时截图"""
        recording = self.get_object()
        runner = _recording_sessions.get(recording.id)

        if not runner:
            return Response(
                {'error': '录制会话未在运行'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        screenshot = runner.capture_screenshot()
        return Response({
            'screenshot': screenshot,
            'running': runner._running,
        })

    @action(detail=True, methods=['get'], url_path='state')
    def get_state(self, request, pk=None):
        """获取录制状态（用于 WebSocket 推送的 HTTP fallback）"""
        recording = self.get_object()
        runner = _recording_sessions.get(recording.id)

        if runner:
            state = runner.get_recording_state()
        else:
            state = {
                'running': False,
                'device_id': recording.device.device_id if recording.device else '',
                'gesture_count': len(recording.steps) if isinstance(recording.steps, list) else 0,
                'resolution': recording.device_resolution,
                'last_screenshot': recording.screenshots.get('last') if recording.screenshots else None,
            }

        return Response(state)

    # ========== 步骤操作 ==========

    @action(detail=True, methods=['post'], url_path='steps/add')
    def add_manual_step(self, request, pk=None):
        """手动添加录制步骤（用于补充或修正）"""
        recording = self.get_object()

        step_data = request.data.get('step', {})
        if not step_data:
            return Response(
                {'error': '缺少步骤数据'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recording.add_step(step_data)
        return Response({
            'message': '步骤已添加',
            'step_count': len(recording.steps) if isinstance(recording.steps, list) else 0,
        })

    @action(detail=True, methods=['post'], url_path='steps/delete')
    def delete_step(self, request, pk=None):
        """删除指定录制步骤"""
        recording = self.get_object()
        step_index = request.data.get('index')

        if step_index is None:
            return Response(
                {'error': '缺少步骤索引'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not isinstance(recording.steps, list):
            return Response({'error': '无步骤可删除'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            recording.steps.pop(step_index)
            recording.save(update_fields=['steps', 'updated_at'])
            return Response({
                'message': '步骤已删除',
                'step_count': len(recording.steps),
            })
        except IndexError:
            return Response(
                {'error': f'无效的步骤索引: {step_index}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=True, methods=['post'], url_path='steps/reorder')
    def reorder_steps(self, request, pk=None):
        """重新排序步骤"""
        recording = self.get_object()
        new_order = request.data.get('order', [])

        if not isinstance(recording.steps, list) or not isinstance(new_order, list):
            return Response(
                {'error': '无效的步骤排序数据'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(new_order) != len(recording.steps):
            return Response(
                {'error': '排序列表长度与步骤数不一致'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            recording.steps = [recording.steps[i] for i in new_order]
            recording.save(update_fields=['steps', 'updated_at'])
            return Response({
                'message': '步骤已重新排序',
                'steps': recording.steps,
            })
        except IndexError:
            return Response(
                {'error': '排序索引无效'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    # ========== 导入到测试用例 ==========

    @action(detail=False, methods=['post'], url_path='import-to-testcase')
    def import_to_testcase(self, request):
        """将录制步骤导入到测试用例的 ui_flow"""
        serializer = AppRecordingImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        recording_id = serializer.validated_data['recording_id']
        test_case_id = serializer.validated_data['test_case_id']
        mode = serializer.validated_data.get('mode', 'append')

        try:
            recording = AppRecording.objects.get(id=recording_id)
        except AppRecording.DoesNotExist:
            return Response(
                {'error': '录制会话不存在'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            test_case = AppTestCase.objects.get(id=test_case_id)
        except AppTestCase.DoesNotExist:
            return Response(
                {'error': '测试用例不存在'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not isinstance(recording.steps, list) or len(recording.steps) == 0:
            return Response(
                {'error': '录制会话没有步骤'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 去掉截图 base64 数据（减小存储），只保留步骤元数据
        clean_steps = []
        for step in recording.steps:
            clean_step = {k: v for k, v in step.items() if k != 'screenshot'}
            clean_steps.append(clean_step)

        # 导入到 ui_flow
        if mode == 'replace':
            if isinstance(test_case.ui_flow, dict):
                test_case.ui_flow = {'steps': clean_steps, **test_case.ui_flow}
            else:
                test_case.ui_flow = {'steps': clean_steps}
        else:
            # append 模式
            if isinstance(test_case.ui_flow, dict):
                existing = test_case.ui_flow.get('steps', [])
                if isinstance(existing, list):
                    clean_steps = existing + clean_steps
            test_case.ui_flow = {'steps': clean_steps}

        test_case.save(update_fields=['ui_flow', 'updated_at'])

        # 关联录制与测试用例
        recording.test_case = test_case
        recording.save(update_fields=['test_case', 'updated_at'])

        return Response({
            'message': f'已导入 {len(clean_steps)} 个步骤到测试用例 "{test_case.name}"',
            'test_case_id': test_case_id,
            'mode': mode,
            'step_count': len(clean_steps),
        })

    # ========== 私有方法 ==========

    def _on_step_captured(self, recording: AppRecording, step: dict):
        """录制引擎回调：步骤被捕获时保存到数据库"""
        try:
            recording.add_step(step)
        except Exception as e:
            logger.error(f"保存录制步骤失败: {e}")
