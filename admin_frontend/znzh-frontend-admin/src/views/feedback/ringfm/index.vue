<template>
  <div class="app-container">
    <el-alert
      title="用户反馈代表主观感受，用于结果质量分析，不直接覆盖健康数据或医学结论。"
      type="info"
      show-icon
      :closable="false"
      class="mb16"
    />

    <el-form ref="queryForm" :model="queryParams" size="small" :inline="true" v-show="showSearch" label-width="82px">
      <el-form-item label="用户ID" prop="userId">
        <el-input v-model="queryParams.userId" clearable placeholder="请输入用户ID" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="研究信号" prop="keyword">
        <el-input v-model="queryParams.keyword" clearable placeholder="名称、ID或说明" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="反馈结论" prop="feedback">
        <el-select v-model="queryParams.feedback" clearable placeholder="全部">
          <el-option label="符合" value="accurate" />
          <el-option label="不符合" value="inaccurate" />
        </el-select>
      </el-form-item>
      <el-form-item label="不符原因" prop="reasonCode">
        <el-select v-model="queryParams.reasonCode" clearable placeholder="全部">
          <el-option v-for="item in reasonOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="观察周期" prop="observationDays">
        <el-select v-model="queryParams.observationDays" clearable placeholder="全部">
          <el-option v-for="days in [7, 15, 30, 90]" :key="days" :label="days + '天'" :value="days" />
        </el-select>
      </el-form-item>
      <el-form-item label="更新时间">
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
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport">导出反馈</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList" />
    </el-row>

    <el-table v-loading="loading" :data="feedbackList">
      <el-table-column label="用户ID" align="center" prop="userId" width="90" />
      <el-table-column label="研究信号" min-width="210">
        <template slot-scope="scope">
          <div class="signal-name">{{ scope.row.diseaseName || scope.row.diseaseId }}</div>
          <div class="muted">{{ scope.row.diseaseId }}</div>
        </template>
      </el-table-column>
      <el-table-column label="周期" align="center" width="75">
        <template slot-scope="scope">{{ scope.row.observationDays }}天</template>
      </el-table-column>
      <el-table-column label="研究指数" align="center" width="115">
        <template slot-scope="scope">{{ scope.row.resultDisplay || scope.row.researchIndex || '-' }}</template>
      </el-table-column>
      <el-table-column label="反馈" align="center" width="95">
        <template slot-scope="scope">
          <el-tag :type="scope.row.feedbackValue === 'accurate' ? 'success' : 'danger'" size="mini">
            {{ feedbackText(scope.row.feedbackValue) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="不符合原因" align="center" width="145">
        <template slot-scope="scope">{{ reasonText(scope.row.reasonCode) }}</template>
      </el-table-column>
      <el-table-column label="用户说明" prop="comment" min-width="210" show-overflow-tooltip>
        <template slot-scope="scope">{{ scope.row.comment || '-' }}</template>
      </el-table-column>
      <el-table-column label="数据截止" align="center" prop="dataCutoff" width="160" show-overflow-tooltip />
      <el-table-column label="更新时间" align="center" prop="updateTime" width="165" />
    </el-table>

    <pagination
      v-show="total > 0"
      :total="total"
      :page.sync="queryParams.pageNum"
      :limit.sync="queryParams.pageSize"
      @pagination="getList"
    />
  </div>
</template>

<script>
import { listRingfmFeedback, exportRingfmFeedback } from '@/api/feedback/ringfm'
import { saveAs } from 'file-saver'

export default {
  name: 'RingfmFeedback',
  data() {
    return {
      loading: false,
      showSearch: true,
      feedbackList: [],
      total: 0,
      dateRange: [],
      reasonOptions: [
        { value: 'too_high', label: '结果偏高' },
        { value: 'too_low', label: '结果偏低' },
        { value: 'feeling_mismatch', label: '与实际感受不符' },
        { value: 'data_issue', label: '数据不准确或缺失' },
        { value: 'unclear', label: '解释看不懂' },
        { value: 'other', label: '其他' }
      ],
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        userId: undefined,
        keyword: undefined,
        feedback: undefined,
        reasonCode: undefined,
        observationDays: undefined
      }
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
      listRingfmFeedback(this.buildQuery()).then(response => {
        this.feedbackList = response.rows || []
        this.total = response.total || 0
      }).finally(() => {
        this.loading = false
      })
    },
    handleQuery() {
      this.queryParams.pageNum = 1
      this.getList()
    },
    resetQuery() {
      this.dateRange = []
      this.resetForm && this.resetForm('queryForm')
      this.handleQuery()
    },
    handleExport() {
      exportRingfmFeedback(this.buildQuery()).then(blob => {
        saveAs(new Blob([blob], { type: 'text/csv;charset=utf-8' }), 'ringfm_feedback.csv')
      })
    },
    feedbackText(value) {
      return value === 'accurate' ? '符合' : value === 'inaccurate' ? '不符合' : '-'
    },
    reasonText(value) {
      const item = this.reasonOptions.find(option => option.value === value)
      return item ? item.label : '-'
    }
  }
}
</script>

<style scoped>
.mb16 { margin-bottom: 16px; }
.signal-name { color: #303133; font-weight: 600; }
.muted { margin-top: 3px; color: #909399; font-size: 12px; }
</style>
