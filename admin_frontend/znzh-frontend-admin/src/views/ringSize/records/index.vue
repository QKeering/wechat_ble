<template>
  <div class="app-container">
    <el-alert
      title="自动识别结果按用户保存为个人测量记录；提交修正后，该条记录会同时成为校准参考数据。不保存上传照片、文件名或算法日志。"
      type="info"
      :closable="false"
      show-icon
      class="mb16"
    />

    <el-form ref="queryForm" :model="queryParams" size="small" :inline="true" label-width="82px">
      <el-form-item label="用户ID" prop="userId">
        <el-input v-model="queryParams.userId" clearable placeholder="请输入用户ID" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="目标手指" prop="targetFinger">
        <el-select v-model="queryParams.targetFinger" clearable placeholder="全部">
          <el-option v-for="item in fingers" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="识别状态" prop="status">
        <el-select v-model="queryParams.status" clearable placeholder="全部">
          <el-option label="识别成功" value="ok" />
          <el-option label="需要重拍" value="needs_retry" />
          <el-option label="服务异常" value="error" />
        </el-select>
      </el-form-item>
      <el-form-item label="修正状态" prop="hasCorrection">
        <el-select v-model="queryParams.hasCorrection" clearable placeholder="全部">
          <el-option label="已提交修正" value="true" />
          <el-option label="未提交修正" value="false" />
        </el-select>
      </el-form-item>
      <el-form-item label="识别版本" prop="recognitionRelease">
        <el-input v-model="queryParams.recognitionRelease" clearable placeholder="如 ring-size-20260920.1" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="记录时间">
        <el-date-picker
          v-model="dateRange"
          style="width: 240px"
          value-format="yyyy-MM-dd"
          type="daterange"
          range-separator="-"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
        />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport">导出记录</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList" />
    </el-row>

    <el-table v-loading="loading" :data="recordList">
      <el-table-column label="ID" align="center" prop="id" width="80" />
      <el-table-column label="用户ID" align="center" prop="userId" width="90" />
      <el-table-column label="目标手指" align="center" width="110">
        <template slot-scope="scope">{{ scope.row.targetFingerLabel || scope.row.targetFinger || '-' }}</template>
      </el-table-column>
      <el-table-column label="状态" align="center" width="100">
        <template slot-scope="scope"><el-tag :type="statusTag(scope.row.status)" size="mini">{{ statusText(scope.row.status) }}</el-tag></template>
      </el-table-column>
      <el-table-column label="自动推荐" align="center" width="100">
        <template slot-scope="scope">{{ scope.row.ringSize ? scope.row.ringSize + ' 号' : '-' }}</template>
      </el-table-column>
      <el-table-column label="用户实际" align="center" width="100">
        <template slot-scope="scope">{{ scope.row.correctedRingSize ? scope.row.correctedRingSize + ' 号' : '-' }}</template>
      </el-table-column>
      <el-table-column label="手指宽度" align="center" width="105">
        <template slot-scope="scope">{{ millimeter(scope.row.measuredFingerWidthMm) }}</template>
      </el-table-column>
      <el-table-column label="推荐内径" align="center" width="105">
        <template slot-scope="scope">{{ millimeter(scope.row.innerDiameterMm) }}</template>
      </el-table-column>
      <el-table-column label="标尺" align="center" prop="referenceKind" width="80" />
      <el-table-column label="失败原因" align="left" prop="failureCode" min-width="140" show-overflow-tooltip />
      <el-table-column label="算法版本" align="center" prop="recognitionRelease" min-width="170" show-overflow-tooltip />
      <el-table-column label="耗时" align="center" width="90">
        <template slot-scope="scope">{{ scope.row.elapsedMs === null || scope.row.elapsedMs === undefined ? '-' : scope.row.elapsedMs + ' ms' }}</template>
      </el-table-column>
      <el-table-column label="记录时间" align="center" prop="createTime" width="160" />
      <el-table-column label="操作" align="center" width="80" fixed="right">
        <template slot-scope="scope"><el-button size="mini" type="text" icon="el-icon-view" @click="handleView(scope.row)">详情</el-button></template>
      </el-table-column>
    </el-table>

    <pagination v-show="total > 0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <el-dialog title="戒号识别记录" :visible.sync="detailOpen" width="900px" append-to-body>
      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="记录ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="用户ID">{{ detail.userId }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ statusText(detail.status) }}</el-descriptions-item>
        <el-descriptions-item label="目标手指">{{ detail.targetFingerLabel || detail.targetFinger || '-' }}</el-descriptions-item>
        <el-descriptions-item label="自动推荐">{{ detail.ringSize ? detail.ringSize + ' 号' : '-' }}</el-descriptions-item>
        <el-descriptions-item label="用户实际">{{ detail.correctedRingSize ? detail.correctedRingSize + ' 号' : '-' }}</el-descriptions-item>
        <el-descriptions-item label="标准卡片">{{ detail.referenceKind || '-' }}</el-descriptions-item>
        <el-descriptions-item label="手指宽度">{{ millimeter(detail.measuredFingerWidthMm) }}</el-descriptions-item>
        <el-descriptions-item label="推荐内径">{{ millimeter(detail.innerDiameterMm) }}</el-descriptions-item>
        <el-descriptions-item label="指围">{{ millimeter(detail.innerCircumferenceMm) }}</el-descriptions-item>
        <el-descriptions-item label="识别服务">{{ detail.provider || '-' }} / {{ detail.model || '-' }}</el-descriptions-item>
        <el-descriptions-item label="计算版本">{{ detail.calculationVersion || '-' }}</el-descriptions-item>
        <el-descriptions-item label="识别版本">{{ detail.recognitionRelease || '-' }}</el-descriptions-item>
        <el-descriptions-item label="失败原因" :span="3">{{ detail.failureCode || '-' }}</el-descriptions-item>
        <el-descriptions-item label="修正说明" :span="2">{{ detail.correctionNote || '-' }}</el-descriptions-item>
        <el-descriptions-item label="提交修正时间">{{ detail.correctedAt || '-' }}</el-descriptions-item>
        <el-descriptions-item label="记录时间">{{ detail.createTime }}</el-descriptions-item>
      </el-descriptions>
      <el-tabs class="mt16" type="border-card">
        <el-tab-pane label="识别数据"><pre class="json-box">{{ pretty(detail.resultData) }}</pre></el-tab-pane>
        <el-tab-pane label="失败诊断"><pre class="json-box">{{ pretty(detail.failureDetails) }}</pre></el-tab-pane>
      </el-tabs>
      <div slot="footer"><el-button @click="detailOpen = false">关闭</el-button></div>
    </el-dialog>
  </div>
</template>

<script>
import { saveAs } from 'file-saver'
import { exportRingSizeRecords, getRingSizeRecord, listRingSizeRecords } from '@/api/ringSize/records'

export default {
  name: 'RingSizeRecords',
  data() {
    return {
      loading: false,
      showSearch: true,
      recordList: [],
      total: 0,
      dateRange: [],
      detailOpen: false,
      detail: {},
      fingers: [
        { value: 'left_thumb', label: '左手拇指' }, { value: 'left_index', label: '左手食指' },
        { value: 'left_middle', label: '左手中指' }, { value: 'left_ring', label: '左手无名指' },
        { value: 'left_little', label: '左手小指' }, { value: 'right_thumb', label: '右手拇指' },
        { value: 'right_index', label: '右手食指' }, { value: 'right_middle', label: '右手中指' },
        { value: 'right_ring', label: '右手无名指' }, { value: 'right_little', label: '右手小指' }
      ],
      queryParams: { pageNum: 1, pageSize: 10, userId: undefined, targetFinger: undefined, status: undefined, hasCorrection: undefined, recognitionRelease: undefined }
    }
  },
  created() {
    this.getList()
  },
  methods: {
    buildQuery() {
      const query = { ...this.queryParams }
      if (this.dateRange && this.dateRange.length === 2) {
        query.beginTime = this.dateRange[0]
        query.endTime = this.dateRange[1]
      }
      return query
    },
    getList() {
      this.loading = true
      listRingSizeRecords(this.buildQuery()).then(response => {
        this.recordList = response.rows || []
        this.total = response.total || 0
      }).finally(() => { this.loading = false })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.dateRange = []
      this.resetForm('queryForm')
      this.handleQuery()
    },
    handleView(row) {
      getRingSizeRecord(row.id).then(response => {
        this.detail = response.data || {}
        this.detailOpen = true
      })
    },
    handleExport() {
      exportRingSizeRecords(this.buildQuery()).then(blob => {
        saveAs(new Blob([blob], { type: 'text/csv;charset=utf-8' }), 'ring_size_recognition_records.csv')
      })
    },
    millimeter(value) {
      return value === null || value === undefined ? '-' : value + ' mm'
    },
    pretty(value) {
      return value === undefined || value === null || value === '' ? '-' : JSON.stringify(value, null, 2)
    },
    statusText(value) {
      return ({ ok: '识别成功', needs_retry: '需要重拍', error: '服务异常' })[value] || value || '-'
    },
    statusTag(value) {
      return ({ ok: 'success', needs_retry: 'warning', error: 'danger' })[value] || 'info'
    }
  }
}
</script>

<style scoped>
.mb16 { margin-bottom: 16px; }
.mt16 { margin-top: 16px; }
.json-box { max-height: 420px; margin: 0; padding: 12px; overflow: auto; white-space: pre-wrap; word-break: break-all; border: 1px solid #ebeef5; border-radius: 4px; background: #f8fafc; font-size: 12px; line-height: 1.6; }
</style>
