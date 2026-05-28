<template>
  <div class="page-container">
    <div class="page-header">
      <h3 class="page-title">录制管理</h3>
      <div class="header-actions">
        <el-button type="primary" :icon="Plus" @click="handleCreate">
          新建录制
        </el-button>
        <el-button :icon="Refresh" @click="loadList">
          刷新
        </el-button>
      </div>
    </div>

    <!-- 录制会话列表 -->
    <el-card shadow="never">
      <el-table
        :data="tableData"
        v-loading="loading"
        stripe
        style="width: 100%"
        @row-click="handleRowClick"
        :row-style="{ cursor: 'pointer' }"
      >
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="录制名称" min-width="200">
          <template #default="{ row }">
            <div class="recording-name">
              <el-icon :size="16" style="margin-right:6px;color:#409eff">
                <VideoCamera />
              </el-icon>
              {{ row.name }}
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="status_display" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small" effect="dark">
              {{ row.status_display }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="device_name" label="设备" width="150">
          <template #default="{ row }">
            <span v-if="row.device_name">{{ row.device_name }}</span>
            <span v-else class="text-muted">未选择</span>
          </template>
        </el-table-column>
        <el-table-column prop="project_name" label="项目" width="150">
          <template #default="{ row }">
            <span v-if="row.project_name">{{ row.project_name }}</span>
            <span v-else class="text-muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="步骤数" width="80" align="center">
          <template #default="{ row }">
            <el-tag type="info" size="small" round>
              {{ row.step_count || 0 }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration" label="时长" width="90">
          <template #default="{ row }">
            {{ formatDuration(row.duration) }}
          </template>
        </el-table-column>
        <el-table-column prop="created_by_name" label="创建人" width="100" />
        <el-table-column prop="created_at" label="创建时间" width="170">
          <template #default="{ row }">
            {{ formatTime(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="handleView(row)">
              查看
            </el-button>
            <el-button
              link
              type="primary"
              size="small"
              @click.stop="handleReplay(row)"
              :disabled="!row.step_count"
            >
              回放
            </el-button>
            <el-button link type="danger" size="small" @click.stop="handleDelete(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          @change="loadList"
        />
      </div>
    </el-card>

    <!-- 创建录制对话框 -->
    <el-dialog
      v-model="createDialogVisible"
      title="新建录制"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form :model="createForm" label-width="100px" size="small">
        <el-form-item label="录制名称" required>
          <el-input v-model="createForm.name" placeholder="如：登录流程录制" />
        </el-form-item>
        <el-form-item label="选择设备" required>
          <el-select v-model="createForm.device" style="width:100%" placeholder="请选择录制设备">
            <el-option
              v-for="d in deviceList"
              :key="d.id"
              :label="`${d.name || d.device_id} (${d.status === 'available' ? '可用' : d.status === 'online' ? '在线' : '已锁定'})`"
              :value="d.id"
              :disabled="d.status === 'locked'"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="所属项目">
          <el-select v-model="createForm.project" style="width:100%" placeholder="选择项目" clearable>
            <el-option v-for="p in projectList" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="handleConfirmCreate">
          确认创建
        </el-button>
      </template>
    </el-dialog>

    <!-- 查看录制对话框（复用 RecordDialog） -->
    <RecordDialog
      v-if="viewRecordingId"
      v-model="viewDialogVisible"
      :recording-id="viewRecordingId"
    />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, VideoCamera } from '@element-plus/icons-vue'
import {
  getRecordingList, createRecording, deleteRecording,
  getDeviceList, getAppProjects
} from '@/api/app-automation'
import RecordDialog from './RecordDialog.vue'

const router = useRouter()

// ---- 列表状态 ----
const loading = ref(false)
const tableData = ref([])
const page = ref(1)
const size = ref(10)
const total = ref(0)

// ---- 创建状态 ----
const createDialogVisible = ref(false)
const creating = ref(false)
const createForm = ref({ name: '', device: null, project: null })
const deviceList = ref([])
const projectList = ref([])

// ---- 查看状态 ----
const viewDialogVisible = ref(false)
const viewRecordingId = ref(null)

// ---- 生命周期 ----
onMounted(() => {
  loadList()
  loadDevices()
  loadProjects()
})

// ---- 列表加载 ----
const loadList = async () => {
  loading.value = true
  try {
    const res = await getRecordingList({ page: page.value, size: size.value })
    const data = res.data?.data || res.data
    tableData.value = data?.results || data || []
    total.value = data?.count || tableData.value.length
  } catch (e) {
    console.error('加载录制列表失败:', e)
  } finally {
    loading.value = false
  }
}

const loadDevices = async () => {
  try {
    // 同时获取 online 和 available 状态的设备（discover 写入的是 online，unlock 后是 available）
    const [resOnline, resAvailable] = await Promise.allSettled([
      getDeviceList({ status: 'online', page_size: 100 }),
      getDeviceList({ status: 'available', page_size: 100 }),
    ])
    const onlineDevices = resOnline.status === 'fulfilled'
      ? (resOnline.value.data?.results || resOnline.value.data?.data?.results || [])
      : []
    const availableDevices = resAvailable.status === 'fulfilled'
      ? (resAvailable.value.data?.results || resAvailable.value.data?.data?.results || [])
      : []
    // 合并去重（按 id）
    const map = new Map()
    ;[...onlineDevices, ...availableDevices].forEach(d => map.set(d.id, d))
    deviceList.value = Array.from(map.values())
  } catch { /* 忽略 */ }
}

const loadProjects = async () => {
  try {
    const res = await getAppProjects()
    const data = res.data?.data?.results || res.data?.results || res.data || []
    projectList.value = Array.isArray(data) ? data : []
  } catch { /* 忽略 */ }
}

// ---- 操作 ----
const handleCreate = () => {
  createForm.value = { name: '', device: null, project: null }
  createDialogVisible.value = true
}

const handleConfirmCreate = async () => {
  if (!createForm.value.name || !createForm.value.device) {
    ElMessage.warning('请填写录制名称并选择设备')
    return
  }

  creating.value = true
  try {
    const res = await createRecording({
      name: createForm.value.name,
      device: createForm.value.device,
      project: createForm.value.project || null,
    })
    const data = res.data?.data || res.data
    ElMessage.success('录制会话已创建')
    createDialogVisible.value = false

    // 打开录制对话框
    viewRecordingId.value = data?.id || data?.recording_id
    viewDialogVisible.value = true
    loadList()
  } catch (e) {
    ElMessage.error('创建失败: ' + (e.response?.data?.error || e.message))
  } finally {
    creating.value = false
  }
}

const handleRowClick = (row) => {
  viewRecordingId.value = row.id
  viewDialogVisible.value = true
}

const handleView = (row) => {
  viewRecordingId.value = row.id
  viewDialogVisible.value = true
}

const handleReplay = (row) => {
  // 跳转到 SceneBuilder 并导入录制步骤
  router.push({
    path: '/app-automation/scene-builder',
    query: { recording_id: row.id }
  })
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确定要删除录制 "${row.name}" 吗？此操作不可恢复。`,
      '确认删除',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }
    )
    await deleteRecording(row.id)
    ElMessage.success('已删除')
    loadList()
  } catch { /* 取消 */ }
}

// ---- 工具函数 ----
const statusTagType = (status) => {
  const map = { pending: 'info', recording: 'danger', completed: 'success', failed: 'warning', stopped: 'info' }
  return map[status] || 'info'
}

const formatDuration = (seconds) => {
  if (!seconds) return '-'
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return m > 0 ? `${m}分${s}秒` : `${s}秒`
}

const formatTime = (t) => {
  if (!t) return '-'
  return new Date(t).toLocaleString('zh-CN')
}
</script>

<style scoped>
.page-container {
  padding: 20px;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.page-title {
  font-size: 20px;
  font-weight: 600;
  color: #303133;
}
.header-actions {
  display: flex;
  gap: 8px;
}
.recording-name {
  display: flex;
  align-items: center;
  font-weight: 500;
}
.text-muted {
  color: #c0c4cc;
}
.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  padding: 16px 0 0;
}
</style>
