<template>
  <el-dialog
    v-model="visible"
    :title="dialogTitle"
    width="95%"
    top="2vh"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    destroy-on-close
    class="record-dialog"
    @closed="handleClosed"
  >
    <!-- 顶部工具栏 -->
    <div class="record-toolbar">
      <div class="toolbar-left">
        <el-tag
          :type="tagType"
          size="default"
          effect="dark"
          class="status-tag"
        >
          <span class="status-dot" :class="tagType"></span>
          {{ statusText }}
        </el-tag>
        <span v-if="isRecording" class="elapsed-time">
          {{ formatElapsed(elapsedSeconds) }}
        </span>
        <span class="step-count">
          <el-icon><List /></el-icon>
          {{ steps.length }} 步
        </span>
      </div>
      <div class="toolbar-right">
        <el-button
          v-if="!isRecording && !isStopped"
          type="success"
          :icon="VideoPlay"
          :loading="starting"
          @click="handleStart"
        >
          开始录制
        </el-button>
        <el-button
          v-if="isRecording"
          type="danger"
          :icon="VideoPause"
          :loading="stopping"
          @click="handleStop"
        >
          停止录制
        </el-button>
        <el-button
          v-if="isStopped && steps.length > 0"
          type="primary"
          :icon="Upload"
          @click="handleImportToSceneBuilder"
        >
          导入到用例编排
        </el-button>
        <el-button
          v-if="isStopped && steps.length > 0"
          :icon="Download"
          @click="handleExportSteps"
        >
          导出步骤
        </el-button>
        <el-button
          v-if="!isRecording || isStopped"
          plain
          :icon="Refresh"
          @click="handleReset"
        >
          重新录制
        </el-button>
      </div>
    </div>

    <!-- 主体区域：设备镜像 + 步骤列表 -->
    <div class="record-body">
      <!-- 左侧：设备镜像 -->
      <div class="device-panel">
        <div class="panel-header">
          <span class="panel-title">
            <el-icon><Monitor /></el-icon>
            设备镜像
          </span>
          <span v-if="deviceInfo" class="device-info">
            {{ deviceInfo.device_name || deviceInfo.device_id }}
            <template v-if="resolution">| {{ resolution.width }}×{{ resolution.height }}</template>
          </span>
        </div>
        <div class="device-screen" ref="screenRef">
          <div v-if="!screenshotBase64 && !isRecording" class="screen-placeholder">
            <el-icon :size="60"><Monitor /></el-icon>
            <p>点击"开始录制"后显示设备画面</p>
          </div>
          <img
            v-if="screenshotBase64"
            :src="'data:image/png;base64,' + screenshotBase64"
            class="screen-image"
            alt="设备截图"
          />
          <!-- 触摸反馈动画 -->
          <div
            v-if="touchIndicator.show"
            class="touch-indicator"
            :style="touchIndicatorStyle"
          ></div>
          <!-- 录制中覆盖层 -->
          <div v-if="isRecording" class="recording-overlay">
            <span class="rec-dot"></span>
            <span class="rec-text">REC</span>
          </div>
        </div>
      </div>

      <!-- 右侧：步骤列表 -->
      <div class="steps-panel">
        <div class="panel-header">
          <span class="panel-title">
            <el-icon><List /></el-icon>
            录制步骤
          </span>
          <el-button
            v-if="isStopped"
            link
            type="primary"
            size="small"
            @click="handleAddManualStep"
          >
            + 手动添加
          </el-button>
        </div>
        <div class="steps-list" ref="stepsListRef">
          <div v-if="steps.length === 0" class="steps-empty">
            <el-icon :size="40"><Mouse /></el-icon>
            <p>{{ isRecording ? '请在设备上操作，步骤将自动记录' : '暂无录制步骤' }}</p>
            <p class="hint">点击、滑动、长按等操作会被自动识别</p>
          </div>
          <TransitionGroup name="step" tag="div" class="steps-group">
            <div
              v-for="(step, idx) in steps"
              :key="idx"
              class="step-item"
              :class="{ 'step-new': idx === steps.length - 1 && isRecording }"
            >
              <span class="step-index">{{ idx + 1 }}</span>
              <span class="step-type-icon">
                <el-icon>
                  <component :is="getStepIcon(step.type)" />
                </el-icon>
              </span>
              <div class="step-info">
                <span class="step-name">{{ step.name || '未命名' }}</span>
                <span class="step-detail">
                  {{ getStepDetail(step) }}
                </span>
              </div>
              <el-button
                v-if="isStopped"
                link
                type="danger"
                size="small"
                @click="handleDeleteStep(idx)"
              >
                <el-icon><Delete /></el-icon>
              </el-button>
            </div>
          </TransitionGroup>
        </div>
      </div>
    </div>

    <!-- 手动添加步骤弹窗 -->
    <el-dialog
      v-model="manualStepVisible"
      title="手动添加步骤"
      width="500px"
      append-to-body
    >
      <el-form :model="manualStepForm" label-width="80px" size="small">
        <el-form-item label="步骤类型">
          <el-select v-model="manualStepForm.type" style="width:100%">
            <el-option label="点击 (tap)" value="click" />
            <el-option label="滑动 (swipe)" value="swipe" />
            <el-option label="长按 (long_press)" value="long_press" />
            <el-option label="双击 (double_click)" value="double_click" />
            <el-option label="输入 (input)" value="input" />
          </el-select>
        </el-form-item>
        <el-form-item label="步骤名称">
          <el-input v-model="manualStepForm.name" placeholder="如：点击登录按钮" />
        </el-form-item>
        <el-form-item v-if="needsCoords(manualStepForm.type)" label="坐标">
          <el-row :gutter="8">
            <el-col :span="12">
              <el-input v-model="manualStepForm.x" placeholder="X坐标">
                <template #prepend>X</template>
              </el-input>
            </el-col>
            <el-col :span="12">
              <el-input v-model="manualStepForm.y" placeholder="Y坐标">
                <template #prepend>Y</template>
              </el-input>
            </el-col>
          </el-row>
        </el-form-item>
        <el-form-item v-if="manualStepForm.type === 'swipe'" label="终点坐标">
          <el-row :gutter="8">
            <el-col :span="12">
              <el-input v-model="manualStepForm.endX" placeholder="终点X">
                <template #prepend>X</template>
              </el-input>
            </el-col>
            <el-col :span="12">
              <el-input v-model="manualStepForm.endY" placeholder="终点Y">
                <template #prepend>Y</template>
              </el-input>
            </el-col>
          </el-row>
        </el-form-item>
        <el-form-item v-if="manualStepForm.type === 'input'" label="输入内容">
          <el-input v-model="manualStepForm.value" placeholder="输入文本内容" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="manualStepVisible = false">取消</el-button>
        <el-button type="primary" @click="confirmManualStep">确认添加</el-button>
      </template>
    </el-dialog>
  </el-dialog>
</template>

<script setup>
import { ref, reactive, computed, watch, onUnmounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  VideoPlay, VideoPause, Upload, Download, Refresh,
  Monitor, List, Mouse, Delete
} from '@element-plus/icons-vue'
import {
  startRecording, stopRecording, getRecordingScreenshot,
  getRecordingState, addRecordingStep, deleteRecordingStep,
  importRecordingToTestCase
} from '@/api/app-automation'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  recordingId: { type: Number, default: null },
  deviceInfo: { type: Object, default: () => ({}) },
  testCaseId: { type: Number, default: null },
})

const emit = defineEmits(['update:modelValue', 'imported'])

// ---- 状态 ----
const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const isRecording = ref(false)
const isStopped = ref(false)
const starting = ref(false)
const stopping = ref(false)
const elapsedSeconds = ref(0)
const screenshotBase64 = ref('')
const resolution = ref(null)
const steps = ref([])
const screenRef = ref(null)
const stepsListRef = ref(null)

// 触摸反馈
const touchIndicator = reactive({ show: false, x: 0, y: 0 })

// 计时器
let elapsedTimer = null
let screenshotTimer = null
let recordingIdInternal = ref(props.recordingId)

// 手动步骤
const manualStepVisible = ref(false)
const manualStepForm = reactive({
  type: 'click', name: '', x: '', y: '', endX: '', endY: '', value: ''
})

// ---- 计算属性 ----
const dialogTitle = computed(() => {
  if (isRecording.value) return '📹 正在录制...'
  if (isStopped.value) return `录制完成 · ${steps.value.length} 个步骤`
  return '录制回放'
})

const statusText = computed(() => {
  if (isRecording.value) return '录制中'
  if (isStopped.value) return '已完成'
  return '未开始'
})

const tagType = computed(() => {
  if (isRecording.value) return 'danger'
  if (isStopped.value) return 'success'
  return 'info'
})

const touchIndicatorStyle = computed(() => ({
  left: `${touchIndicator.x}px`,
  top: `${touchIndicator.y}px`,
}))

// ---- Watch ----
watch(() => props.recordingId, (val) => {
  recordingIdInternal.value = val
})

watch(visible, async (val) => {
  if (val) {
    await nextTick()
    resetState()
    if (recordingIdInternal.value) {
      await loadExistingRecording()
    }
  }
})

// ---- 公共方法 ----
const resetState = () => {
  isRecording.value = false
  isStopped.value = false
  elapsedSeconds.value = 0
  screenshotBase64.value = ''
  steps.value = []
  clearTimers()
}

const clearTimers = () => {
  if (elapsedTimer) { clearInterval(elapsedTimer); elapsedTimer = null }
  if (screenshotTimer) { clearInterval(screenshotTimer); screenshotTimer = null }
}

// ---- 录制控制 ----
const handleStart = async () => {
  starting.value = true
  try {
    const res = await startRecording(recordingIdInternal.value)
    const data = res.data?.data || res.data
    isRecording.value = true
    isStopped.value = false
    if (data?.resolution) {
      resolution.value = data.resolution
    }

    // 启动计时器
    elapsedSeconds.value = 0
    elapsedTimer = setInterval(() => { elapsedSeconds.value++ }, 1000)

    // 启动截图轮询
    startScreenshotPolling()

    // 启动状态轮询（获取实时步骤更新）
    startStatePolling()

    ElMessage.success('录制已开始')
  } catch (e) {
    ElMessage.error('开始录制失败: ' + (e.response?.data?.error || e.message))
  } finally {
    starting.value = false
  }
}

const handleStop = async () => {
  stopping.value = true
  try {
    const res = await stopRecording(recordingIdInternal.value)
    const data = res.data?.data || res.data
    isRecording.value = false
    isStopped.value = true
    clearTimers()

    // 加载停止后的完整步骤
    if (data?.recording?.steps) {
      steps.value = data.recording.steps || []
    }
    // 获取最终截图
    await fetchScreenshot()

    ElMessage.success(`录制已停止，共 ${data?.step_count || steps.value.length} 步`)
  } catch (e) {
    ElMessage.error('停止录制失败: ' + (e.response?.data?.error || e.message))
  } finally {
    stopping.value = false
  }
}

const handleReset = async () => {
  try {
    await ElMessageBox.confirm('确定要重新录制吗？当前步骤将被清除。', '确认', {
      confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning'
    })
    resetState()
    ElMessage.info('已重置，可以重新开始录制')
  } catch { /* 取消 */ }
}

// ---- 截图轮询 ----
const startScreenshotPolling = () => {
  screenshotTimer = setInterval(fetchScreenshot, 800)
  fetchScreenshot() // 立即获取第一帧
}

const fetchScreenshot = async () => {
  if (!isRecording.value && !isStopped.value) return
  try {
    const res = await getRecordingScreenshot(recordingIdInternal.value)
    const screenshot = res.data?.screenshot || res.data
    if (screenshot?.base64) {
      screenshotBase64.value = screenshot.base64
    }
  } catch { /* 忽略轮询错误 */ }
}

// ---- 状态轮询 ----
let stateTimer = null
const startStatePolling = () => {
  stateTimer = setInterval(fetchState, 1000)
}

const fetchState = async () => {
  if (!isRecording.value) {
    if (stateTimer) { clearInterval(stateTimer); stateTimer = null }
    return
  }
  try {
    const res = await getRecordingState(recordingIdInternal.value)
    const data = res.data?.data || res.data
    if (data?.gesture_count !== undefined) {
      // 可以选择重新加载完整步骤，但为减少请求，仅在停止时加载
    }
  } catch { /* 忽略 */ }
}

// ---- 加载已有录制 ----
const loadExistingRecording = async () => {
  try {
    const { getRecordingDetail } = await import('@/api/app-automation')
    const res = await getRecordingDetail(recordingIdInternal.value)
    const data = res.data?.data || res.data
    if (data?.status === 'completed' || data?.status === 'stopped') {
      steps.value = data.steps || []
      resolution.value = data.device_resolution
      isStopped.value = true
    }
  } catch { /* 忽略 */ }
}

// ---- 步骤操作 ----
const handleAddManualStep = async () => {
  manualStepForm.type = 'click'
  manualStepForm.name = ''
  manualStepForm.x = ''
  manualStepForm.y = ''
  manualStepForm.endX = ''
  manualStepForm.endY = ''
  manualStepForm.value = ''
  manualStepVisible.value = true
}

const confirmManualStep = async () => {
  const step = {
    type: manualStepForm.type,
    name: manualStepForm.name || `${getStepTypeName(manualStepForm.type)} (手动)`,
    config: {},
  }

  if (needsCoords(manualStepForm.type)) {
    step.config.selector_type = 'pos'
    step.config.selector = `${manualStepForm.x},${manualStepForm.y}`
  }

  if (manualStepForm.type === 'swipe') {
    step.config.start = [parseInt(manualStepForm.x) || 0, parseInt(manualStepForm.y) || 0]
    step.config.end = [parseInt(manualStepForm.endX) || 0, parseInt(manualStepForm.endY) || 0]
    step.config.selector_type = 'pos'
  }

  if (manualStepForm.type === 'input') {
    step.config.value = manualStepForm.value
  }

  try {
    await addRecordingStep(recordingIdInternal.value, step)
    steps.value.push(step)
    manualStepVisible.value = false
    ElMessage.success('步骤已添加')

    // 滚动到底部
    nextTick(() => {
      if (stepsListRef.value) {
        stepsListRef.value.scrollTop = stepsListRef.value.scrollHeight
      }
    })
  } catch (e) {
    // 如果 API 不可用，直接本地添加
    steps.value.push(step)
    manualStepVisible.value = false
    ElMessage.success('步骤已添加（本地）')
  }
}

const handleDeleteStep = async (idx) => {
  try {
    await ElMessageBox.confirm(`确定要删除第 ${idx + 1} 步吗？`, '确认删除', {
      confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning'
    })
    await deleteRecordingStep(recordingIdInternal.value, idx)
    steps.value.splice(idx, 1)
    ElMessage.success('步骤已删除')
  } catch { /* 取消 */ }
}

// ---- 导入到 SceneBuilder ----
const handleImportToSceneBuilder = async () => {
  if (!props.testCaseId) {
    ElMessage.warning('请先在 SceneBuilder 中创建或选择一个用例')
    return
  }

  try {
    const { value: mode } = await ElMessageBox.prompt(
      '选择导入模式：\n\n输入 "replace" → 替换现有步骤\n输入 "append" → 追加到现有步骤末尾',
      '导入模式',
      {
        confirmButtonText: '导入',
        cancelButtonText: '取消',
        inputValue: 'append',
        inputPattern: /^(replace|append)$/,
        inputErrorMessage: '请输入 replace 或 append',
      }
    )

    const cleanSteps = steps.value.map(s => {
      const { screenshot, ...rest } = s
      return rest
    })

    const res = await importRecordingToTestCase({
      recording_id: recordingIdInternal.value,
      test_case_id: props.testCaseId,
      mode,
    })

    ElMessage.success(res.data?.message || '导入成功')
    visible.value = false
    emit('imported', { steps: cleanSteps, mode, testCaseId: props.testCaseId })
  } catch (e) {
    if (e !== 'cancel') {
      // 如果不是用户取消，尝试本地导入
      const cleanSteps = steps.value.map(s => {
        const { screenshot, ...rest } = s
        return rest
      })
      emit('imported', { steps: cleanSteps, mode: 'append', testCaseId: props.testCaseId })
      visible.value = false
      ElMessage.success('已导入到用例编排（本地）')
    }
  }
}

const handleExportSteps = () => {
  const cleanSteps = steps.value.map(s => {
    const { screenshot, ...rest } = s
    return rest
  })
  const json = JSON.stringify(cleanSteps, null, 2)
  const blob = new Blob([json], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `recording-steps-${Date.now()}.json`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('步骤已导出')
}

// ---- 关闭 ----
const handleClosed = () => {
  clearTimers()
  if (stateTimer) { clearInterval(stateTimer); stateTimer = null }
}

// ---- 工具函数 ----
const formatElapsed = (seconds) => {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

const getStepIcon = (type) => {
  const icons = {
    click: 'Mouse', touch: 'Mouse', double_click: 'Mouse',
    swipe: 'Mouse', long_press: 'Mouse',
    input: 'Mouse', wait: 'Mouse', assert: 'Mouse'
  }
  return icons[type] || 'Mouse'
}

const getStepDetail = (step) => {
  const cfg = step.config || {}
  if (cfg.selector_type === 'pos' && cfg.selector) {
    return `坐标 (${cfg.selector})`
  }
  if (step.type === 'swipe') {
    const start = Array.isArray(cfg.start) ? cfg.start.join(',') : cfg.start || ''
    const end = Array.isArray(cfg.end) ? cfg.end.join(',') : cfg.end || ''
    return `${start} → ${end}`
  }
  if (step.type === 'input') {
    return `输入: ${cfg.value || ''}`
  }
  return ''
}

const needsCoords = (type) => ['click', 'tap', 'long_press', 'swipe', 'double_click'].includes(type)

const getStepTypeName = (type) => {
  const names = {
    click: '点击', tap: '点击', swipe: '滑动',
    long_press: '长按', double_click: '双击', input: '输入',
  }
  return names[type] || type
}

onUnmounted(() => {
  clearTimers()
  if (stateTimer) { clearInterval(stateTimer) }
})
</script>

<style scoped>
.record-dialog :deep(.el-dialog__body) {
  padding: 12px 20px 20px;
}

/* ---- 工具栏 ---- */
.record-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 16px;
  margin-bottom: 12px;
  background: #f5f7fa;
  border-radius: 8px;
  border: 1px solid #ebeef5;
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.toolbar-right {
  display: flex;
  gap: 8px;
}
.status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 6px;
}
.status-dot.danger {
  background: #f56c6c;
  animation: pulse 1.2s infinite;
}
.status-dot.success { background: #67c23a; }
.status-dot.info { background: #909399; }
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}
.elapsed-time {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
  font-variant-numeric: tabular-nums;
  font-family: 'Consolas', 'Courier New', monospace;
}
.step-count {
  font-size: 13px;
  color: #606266;
  display: flex;
  align-items: center;
  gap: 4px;
}

/* ---- 主体 ---- */
.record-body {
  display: flex;
  gap: 16px;
  height: calc(100vh - 280px);
  min-height: 500px;
}

/* ---- 左侧设备面板 ---- */
.device-panel {
  flex: 0 0 380px;
  display: flex;
  flex-direction: column;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  overflow: hidden;
  background: #fff;
}
.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  border-bottom: 1px solid #ebeef5;
  background: #fafafa;
}
.panel-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
  display: flex;
  align-items: center;
  gap: 6px;
}
.device-info {
  font-size: 12px;
  color: #909399;
}
.device-screen {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  background: #1a1a2e;
  overflow: hidden;
}
.screen-placeholder {
  text-align: center;
  color: #606266;
}
.screen-placeholder p {
  margin-top: 12px;
  font-size: 13px;
}
.screen-image {
  width: 100%;
  height: 100%;
  object-fit: contain;
  user-select: none;
  -webkit-user-drag: none;
}
.touch-indicator {
  position: absolute;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: rgba(64, 158, 255, 0.3);
  border: 2px solid #409eff;
  transform: translate(-50%, -50%);
  pointer-events: none;
  animation: touch-ripple 0.6s ease-out;
}
@keyframes touch-ripple {
  0% { transform: translate(-50%, -50%) scale(0.5); opacity: 1; }
  100% { transform: translate(-50%, -50%) scale(1.5); opacity: 0; }
}
.recording-overlay {
  position: absolute;
  top: 8px;
  left: 12px;
  display: flex;
  align-items: center;
  gap: 6px;
  background: rgba(0, 0, 0, 0.6);
  padding: 4px 10px;
  border-radius: 4px;
}
.rec-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #f56c6c;
  animation: pulse 1.2s infinite;
}
.rec-text {
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 2px;
}

/* ---- 右侧步骤面板 ---- */
.steps-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  overflow: hidden;
  background: #fff;
}
.steps-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}
.steps-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #909399;
}
.steps-empty p {
  margin: 4px 0;
  font-size: 13px;
}
.steps-empty .hint {
  font-size: 12px;
  color: #c0c4cc;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 6px;
  margin-bottom: 6px;
  background: #f5f7fa;
  border: 1px solid #ebeef5;
  transition: all 0.3s ease;
}
.step-item:hover {
  background: #ecf5ff;
  border-color: #c6e2ff;
}
.step-item.step-new {
  background: #f0f9eb;
  border-color: #c2e7b0;
  animation: step-highlight 1.5s ease-out;
}
@keyframes step-highlight {
  0% { background: #e1f3d8; transform: scale(1.02); }
  100% { background: #f0f9eb; transform: scale(1); }
}
.step-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 12px;
  background: #409eff;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}
.step-type-icon {
  color: #909399;
  font-size: 16px;
  flex-shrink: 0;
}
.step-info {
  flex: 1;
  min-width: 0;
}
.step-name {
  display: block;
  font-size: 13px;
  font-weight: 500;
  color: #303133;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.step-detail {
  display: block;
  font-size: 11px;
  color: #909399;
  margin-top: 2px;
}

/* TransitionGroup 动画 */
.step-enter-active {
  transition: all 0.4s ease;
}
.step-enter-from {
  opacity: 0;
  transform: translateY(-10px);
}
.step-leave-active {
  transition: all 0.3s ease;
}
.step-leave-to {
  opacity: 0;
  transform: translateX(20px);
}
.step-move {
  transition: transform 0.3s ease;
}

/* 响应式 */
@media screen and (max-width: 900px) {
  .record-body {
    flex-direction: column;
    height: auto;
  }
  .device-panel {
    flex: 0 0 300px;
    max-height: 40vh;
  }
}
</style>
