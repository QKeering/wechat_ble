<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch && activeTab !== 'l19'" label-width="72px">
      <el-form-item label="用户ID" prop="userId">
        <el-input
          v-model="queryParams.userId"
          placeholder="请输入用户ID"
          clearable
          style="width: 140px"
          @keyup.enter.native="handleQuery"
        />
      </el-form-item>
      <el-form-item label="Mac地址" prop="deviceMac">
        <el-input
          v-model="queryParams.deviceMac"
          placeholder="请输入设备Mac"
          clearable
          style="width: 220px"
          @keyup.enter.native="handleQuery"
        />
      </el-form-item>
      <el-form-item label="记录时间">
        <el-date-picker
          v-model="daterangeRecordTime"
          style="width: 260px"
          value-format="yyyy-MM-dd HH:mm:ss"
          type="datetimerange"
          range-separator="-"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
        />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <right-toolbar :showSearch.sync="showSearch" @queryTable="refreshActiveTab"></right-toolbar>
    </el-row>

    <el-tabs v-model="activeTab" @tab-click="handleTabChange">
      <el-tab-pane label="电量记录" name="battery" />
      <el-tab-pane label="测量异常" name="measurement" />
      <el-tab-pane label="L19 激活追踪" name="l19" />
    </el-tabs>

    <el-table v-if="activeTab === 'battery'" v-loading="loading" :data="batteryLogList">
      <el-table-column label="ID" align="center" prop="id" width="90" />
      <el-table-column label="用户ID" align="center" prop="userId" width="100" />
      <el-table-column label="用户编码" align="center" prop="userCode" min-width="140" show-overflow-tooltip />
      <el-table-column label="昵称" align="center" prop="nickName" min-width="120" show-overflow-tooltip />
      <el-table-column label="手机号" align="center" prop="phone" min-width="120" show-overflow-tooltip />
      <el-table-column label="Mac地址" align="center" prop="deviceMac" min-width="170" show-overflow-tooltip />
      <el-table-column label="真实电量" align="center" prop="realBattery" width="110">
        <template slot-scope="scope">
          <span>{{ scope.row.realBattery }}%</span>
        </template>
      </el-table-column>
      <el-table-column label="显示电量" align="center" prop="displayBattery" width="110">
        <template slot-scope="scope">
          <span>{{ scope.row.displayBattery == null ? '-' : `${scope.row.displayBattery}%` }}</span>
        </template>
      </el-table-column>
      <el-table-column label="来源" align="center" prop="source" min-width="130" show-overflow-tooltip />
      <el-table-column label="记录时间" align="center" prop="recordTime" width="180">
        <template slot-scope="scope">
          <span>{{ parseTime(scope.row.recordTime) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="入库时间" align="center" prop="createTime" width="180">
        <template slot-scope="scope">
          <span>{{ parseTime(scope.row.createTime) }}</span>
        </template>
      </el-table-column>
    </el-table>

    <el-table v-else-if="activeTab === 'measurement'" v-loading="loading" :data="measurementAnomalyList">
      <el-table-column type="expand" width="45">
        <template slot-scope="scope">
          <div class="anomaly-detail-title">异常详情</div>
          <pre class="anomaly-detail">{{ formatDetails(scope.row.details) }}</pre>
        </template>
      </el-table-column>
      <el-table-column label="ID" align="center" prop="id" width="90" />
      <el-table-column label="用户ID" align="center" prop="userId" width="100" />
      <el-table-column label="用户编码" align="center" prop="userCode" min-width="130" show-overflow-tooltip />
      <el-table-column label="昵称" align="center" prop="nickName" min-width="110" show-overflow-tooltip />
      <el-table-column label="Mac地址" align="center" prop="deviceMac" min-width="170" show-overflow-tooltip />
      <el-table-column label="测量类型" align="center" prop="measurementType" width="130" />
      <el-table-column label="异常情况" align="left" prop="anomaly" min-width="210" show-overflow-tooltip />
      <el-table-column label="阶段" align="center" prop="stage" min-width="120" show-overflow-tooltip />
      <el-table-column label="佩戴状态" align="center" prop="wearStatus" width="110">
        <template slot-scope="scope">
          <span>{{ scope.row.wearStatus || '-' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="已有数据" align="left" min-width="220" show-overflow-tooltip>
        <template slot-scope="scope">
          <span>{{ formatMeasurementValues(scope.row.values) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="耗时" align="center" prop="elapsedMs" width="100">
        <template slot-scope="scope">
          <span>{{ formatDuration(scope.row.elapsedMs) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="异常时间" align="center" prop="recordTime" width="180">
        <template slot-scope="scope">
          <span>{{ parseTime(scope.row.recordTime) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="版本" align="center" prop="buildTag" min-width="160" show-overflow-tooltip />
    </el-table>

    <div v-else class="l19-usage-tracker" v-loading="l19Loading">
      <el-alert
        title="激活：清单内设备首次上报真实电量；当日使用：当天至少上报一次真实电量。仅保存设备追踪字段，不导入收货人、电话和地址。"
        type="info"
        :closable="false"
        show-icon
      />
      <el-row :gutter="12" class="l19-summary-row">
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>清单设备</div><strong>{{ l19Summary.inventoryTotal }}</strong><span>台</span></div></el-col>
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>累计激活</div><strong>{{ l19Summary.activatedTotal }}</strong><span>台</span></div></el-col>
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>尚未激活</div><strong>{{ l19Summary.unactivatedTotal }}</strong><span>台</span></div></el-col>
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>已绑定</div><strong>{{ l19Summary.boundTotal }}</strong><span>台</span></div></el-col>
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>{{ l19Summary.selectedDate || '当日' }} 使用</div><strong>{{ l19Summary.activeToday }}</strong><span>台</span></div></el-col>
        <el-col :xs="12" :sm="8" :lg="4"><div class="l19-summary-card"><div>{{ l19Summary.selectedDate || '当日' }} 新激活</div><strong>{{ l19Summary.activationToday }}</strong><span>台</span></div></el-col>
      </el-row>

      <el-form size="small" :inline="true" class="l19-toolbar">
        <el-form-item label="统计区间">
          <el-date-picker v-model="l19DateRange" type="daterange" value-format="yyyy-MM-dd" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" style="width: 250px" />
        </el-form-item>
        <el-form-item><el-button type="primary" icon="el-icon-search" @click="handleL19Query">刷新统计</el-button></el-form-item>
        <el-form-item>
          <el-upload ref="l19InventoryUpload" action="#" accept=".xlsx" :auto-upload="false" :show-file-list="false" :on-change="handleL19InventoryFileChange">
            <el-button :loading="l19Importing" icon="el-icon-upload2">导入 L19 清单</el-button>
          </el-upload>
        </el-form-item>
      </el-form>

      <h4 class="l19-section-title">每日使用与激活</h4>
      <el-table border size="mini" :data="l19DailyList" class="l19-daily-table">
        <el-table-column label="日期" align="center" prop="date" width="130" />
        <el-table-column label="当天有使用" align="center" prop="activeDevices" />
        <el-table-column label="当天新激活" align="center" prop="activatedDevices" />
        <el-table-column label="电量上报次数" align="center" prop="batteryReports" />
      </el-table>

      <h4 class="l19-section-title">设备明细</h4>
      <el-form size="small" :inline="true" class="l19-device-filter">
        <el-form-item><el-input v-model="l19Query.keyword" placeholder="MAC 或设备名称" clearable style="width: 220px" @keyup.enter.native="handleL19DeviceQuery" /></el-form-item>
        <el-form-item>
          <el-select v-model="l19Query.status" clearable placeholder="设备状态" style="width: 140px">
            <el-option label="已激活" value="activated" />
            <el-option label="已绑定未激活" value="bound" />
            <el-option label="未激活" value="pending" />
          </el-select>
        </el-form-item>
        <el-form-item><el-button icon="el-icon-search" @click="handleL19DeviceQuery">查询设备</el-button></el-form-item>
      </el-form>
      <el-table border :data="l19DeviceList">
        <el-table-column label="MAC 地址" align="center" prop="mac" min-width="170" />
        <el-table-column label="设备名称" align="center" prop="deviceName" min-width="150" show-overflow-tooltip />
        <el-table-column label="指圈" align="center" prop="ringSize" width="90" />
        <el-table-column label="状态" align="center" prop="status" width="130">
          <template slot-scope="scope">
            <el-tag v-if="scope.row.status === 'activated'" type="success">已激活</el-tag>
            <el-tag v-else-if="scope.row.status === 'bound'" type="warning">已绑定未激活</el-tag>
            <el-tag v-else type="info">未激活</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="绑定用户" align="center" min-width="120" show-overflow-tooltip>
          <template slot-scope="scope"><span>{{ scope.row.boundNickName || (scope.row.boundUserId ? `用户 ${scope.row.boundUserId}` : '-') }}</span></template>
        </el-table-column>
        <el-table-column label="首次上报" align="center" prop="firstSeen" width="180"><template slot-scope="scope"><span>{{ scope.row.firstSeen || '-' }}</span></template></el-table-column>
        <el-table-column label="最近上报" align="center" prop="lastSeen" width="180"><template slot-scope="scope"><span>{{ scope.row.lastSeen || '-' }}</span></template></el-table-column>
        <el-table-column label="最新电量" align="center" width="100"><template slot-scope="scope"><span>{{ scope.row.realBattery == null ? '-' : `${scope.row.realBattery}%` }}</span></template></el-table-column>
        <el-table-column label="上报次数" align="center" prop="reportCount" width="100" />
      </el-table>
      <pagination v-show="l19Total > 0" :total="l19Total" :page.sync="l19Query.pageNum" :limit.sync="l19Query.pageSize" @pagination="loadL19Devices" />
    </div>

    <pagination
      v-show="activeTab !== 'l19' && total > 0"
      :total="total"
      :page.sync="queryParams.pageNum"
      :limit.sync="queryParams.pageSize"
      @pagination="getList"
    />
  </div>
</template>

<script>
import {
  getUserBatteryLogList,
  getUserMeasurementAnomalyList,
  getL19UsageDaily,
  getL19UsageDevices,
  getL19UsageSummary,
  importL19Inventory
} from '@/api/user/user'

function formatDate(value) {
  const date = new Date(value)
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export default {
  name: 'UserBatteryLog',
  data() {
    const today = new Date()
    const thirtyDaysAgo = new Date(today)
    thirtyDaysAgo.setDate(today.getDate() - 29)
    return {
      loading: false,
      l19Loading: false,
      l19Importing: false,
      showSearch: true,
      activeTab: 'battery',
      total: 0,
      batteryLogList: [],
      measurementAnomalyList: [],
      daterangeRecordTime: [],
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        userId: undefined,
        deviceMac: undefined,
        beginTime: undefined,
        endTime: undefined
      },
      l19DateRange: [formatDate(thirtyDaysAgo), formatDate(today)],
      l19Summary: {
        inventoryTotal: 0,
        activatedTotal: 0,
        unactivatedTotal: 0,
        boundTotal: 0,
        activeToday: 0,
        activationToday: 0,
        selectedDate: ''
      },
      l19DailyList: [],
      l19DeviceList: [],
      l19Total: 0,
      l19Query: {
        pageNum: 1,
        pageSize: 20,
        keyword: undefined,
        status: undefined
      }
    }
  },
  created() {
    this.getList()
  },
  methods: {
    getList() {
      if (this.activeTab === 'l19') {
        this.loadL19Data()
        return
      }
      this.loading = true
      const params = { ...this.queryParams }
      if (this.daterangeRecordTime && this.daterangeRecordTime.length === 2) {
        params.beginTime = this.daterangeRecordTime[0]
        params.endTime = this.daterangeRecordTime[1]
      } else {
        params.beginTime = undefined
        params.endTime = undefined
      }
      const requestList = this.activeTab === 'measurement'
        ? getUserMeasurementAnomalyList
        : getUserBatteryLogList
      const requestedTab = this.activeTab
      requestList(params)
        .then(response => {
          if (requestedTab === 'measurement') {
            this.measurementAnomalyList = response.rows || []
          } else {
            this.batteryLogList = response.rows || []
          }
          if (requestedTab === this.activeTab) this.total = response.total || 0
        })
        .finally(() => {
          if (requestedTab === this.activeTab) this.loading = false
        })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    refreshActiveTab() {
      if (this.activeTab === 'l19') this.loadL19Data()
      else this.getList()
    },
    handleTabChange() {
      this.queryParams.pageNum = 1
      this.total = 0
      if (this.activeTab === 'l19') this.loadL19Data()
      else this.getList()
    },
    l19Range() {
      const range = this.l19DateRange || []
      return {
        beginDate: range[0] || undefined,
        endDate: range[1] || undefined
      }
    },
    loadL19Data() {
      this.l19Loading = true
      const range = this.l19Range()
      return Promise.all([
        getL19UsageSummary({ date: range.endDate }),
        getL19UsageDaily(range),
        this.loadL19Devices()
      ])
        .then(([summaryResponse, dailyResponse]) => {
          this.l19Summary = { ...this.l19Summary, ...(summaryResponse.data || {}) }
          this.l19DailyList = dailyResponse.data || []
        })
        .finally(() => {
          this.l19Loading = false
        })
    },
    loadL19Devices() {
      return getL19UsageDevices(this.l19Query).then(response => {
        this.l19DeviceList = response.rows || []
        this.l19Total = response.total || 0
      })
    },
    handleL19Query() {
      this.loadL19Data()
    },
    handleL19DeviceQuery() {
      this.l19Query.pageNum = 1
      this.loadL19Devices()
    },
    handleL19InventoryFileChange(file) {
      const rawFile = file && file.raw
      if (!rawFile || !/\.xlsx$/i.test(rawFile.name || '')) {
        this.$modal.msgError('请选择 .xlsx 格式的 L19 库存清单')
        return
      }
      const formData = new FormData()
      formData.append('file', rawFile)
      this.l19Importing = true
      importL19Inventory(formData)
        .then(response => {
          this.$modal.msgSuccess(response.msg || 'L19 清单导入完成')
          if (this.$refs.l19InventoryUpload) this.$refs.l19InventoryUpload.clearFiles()
          this.l19Query.pageNum = 1
          return this.loadL19Data()
        })
        .finally(() => {
          this.l19Importing = false
        })
    },
    formatDuration(value) {
      const milliseconds = Number(value)
      if (!Number.isFinite(milliseconds) || milliseconds <= 0) return '-'
      if (milliseconds < 1000) return `${milliseconds}ms`
      return `${(milliseconds / 1000).toFixed(milliseconds < 10000 ? 1 : 0)}秒`
    },
    formatMeasurementValues(values) {
      if (!values || typeof values !== 'object') return '-'
      const labels = {
        heartRate: '心率',
        hrv: 'HRV',
        spo2: '血氧',
        temperature: '温度'
      }
      const units = {
        heartRate: 'bpm',
        hrv: 'ms',
        spo2: '%',
        temperature: '℃'
      }
      const result = Object.keys(labels)
        .filter(key => values[key] !== null && values[key] !== undefined && values[key] !== '')
        .map(key => `${labels[key]} ${values[key]}${units[key]}`)
      return result.length ? result.join('，') : '-'
    },
    formatDetails(details) {
      if (!details) return '-'
      try {
        return JSON.stringify(details, null, 2)
      } catch (error) {
        return String(details)
      }
    },
    resetQuery() {
      this.daterangeRecordTime = []
      this.resetForm('queryForm')
      this.handleQuery()
    }
  }
}
</script>

<style scoped>
.anomaly-detail-title {
  margin-bottom: 8px;
  color: #303133;
  font-weight: 600;
}

.anomaly-detail {
  max-height: 360px;
  margin: 0;
  padding: 12px;
  overflow: auto;
  color: #606266;
  background: #f7f8fa;
  border-radius: 4px;
  white-space: pre-wrap;
  word-break: break-all;
}

.l19-usage-tracker {
  min-height: 220px;
}

.l19-summary-row {
  margin: 12px 0 4px;
}

.l19-summary-card {
  min-height: 92px;
  margin-bottom: 12px;
  padding: 15px 18px;
  color: #606266;
  background: #f6f9ff;
  border-radius: 6px;
}

.l19-summary-card strong {
  display: inline-block;
  margin-top: 8px;
  margin-right: 5px;
  color: #2f69d9;
  font-size: 28px;
  line-height: 1;
}

.l19-toolbar,
.l19-device-filter {
  margin-top: 8px;
}

.l19-section-title {
  margin: 18px 0 10px;
  color: #303133;
}

.l19-daily-table {
  max-width: 760px;
}
</style>
