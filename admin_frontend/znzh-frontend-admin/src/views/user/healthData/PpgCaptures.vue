<template>
  <div class="ppg-entry">
    <el-button type="primary" plain size="small" icon="el-icon-data-line" @click="openList">PPG采集记录</el-button>
    <span class="ppg-tip">按用户查看已提交的原始波形，独立于每日健康汇总</span>
    <el-dialog title="PPG采集记录" :visible.sync="open" width="92%" append-to-body>
      <el-form inline size="small" @submit.native.prevent>
        <el-form-item label="用户ID"><el-input v-model="query.userId" clearable placeholder="留空查看全部" @keyup.enter.native="search" /></el-form-item>
        <el-button type="primary" size="small" @click="search">查询</el-button>
      </el-form>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <el-table :data="rows" v-loading="loading" border size="small" empty-text="暂无已保存的PPG采集记录">
        <el-table-column prop="userId" label="用户ID" width="85" />
        <el-table-column prop="capturedAt" label="采集时间（含时区）" min-width="210" />
        <el-table-column prop="deviceModel" label="设备" min-width="120" />
        <el-table-column label="采样率" width="130"><template slot-scope="s">{{ s.row.sourceHz }} → {{ s.row.targetHz }} Hz</template></el-table-column>
        <el-table-column prop="sampleCount" label="原始点数/通道" width="120" />
        <el-table-column prop="durationSeconds" label="实际时长(秒)" width="110" />
        <el-table-column label="评估状态" min-width="150"><template slot-scope="s">{{ s.row.assessment.isDemo ? '模拟结果' : s.row.assessment.status || '已保存' }}</template></el-table-column>
        <el-table-column label="展示参考年龄" width="110"><template slot-scope="s">{{ s.row.assessment.biologicalAge == null ? '—' : s.row.assessment.biologicalAge }}</template></el-table-column>
        <el-table-column label="操作" width="100"><template slot-scope="s"><el-button type="text" @click="view(s.row)">查看波形</el-button></template></el-table-column>
      </el-table>
      <pagination v-show="total > 0" :total="total" :page.sync="query.pageNum" :limit.sync="query.pageSize" @pagination="load" />
    </el-dialog>
    <el-dialog title="PPG原始采集详情" :visible.sync="detailOpen" width="90%" append-to-body @opened="draw" @closed="dispose">
      <div v-loading="detailLoading">
        <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
        <template v-if="detail">
          <el-descriptions border :column="2" size="small">
            <el-descriptions-item label="用户ID">{{ detail.userId }}</el-descriptions-item>
            <el-descriptions-item label="采集编号">{{ detail.captureId }}</el-descriptions-item>
            <el-descriptions-item label="采集时间">{{ detail.capturedAt }}</el-descriptions-item>
            <el-descriptions-item label="设备/固件">{{ detail.deviceModel }} / {{ detail.firmwareVersion }}</el-descriptions-item>
            <el-descriptions-item label="原始/提交采样率">{{ detail.sourceHz }} / {{ detail.targetHz }} Hz</el-descriptions-item>
            <el-descriptions-item label="原始点数/实际时长">{{ detail.sampleCount }} 点 / {{ detail.durationSeconds }} 秒</el-descriptions-item>
          </el-descriptions>
          <el-alert title="下图为保存的原始ADC/加速度数据，非补点后的波形；评估失败仍保留采集记录。历史未保存的数据不会自动补回。" type="info" :closable="false" />
          <el-select v-model="channel" size="small" @change="draw" style="margin:12px 0"><el-option v-for="item in channels" :key="item.key" :value="item.key" :label="item.label" /></el-select>
          <el-button size="small" @click="download">下载该条原始JSON</el-button>
          <div ref="chart" style="width:100%;height:320px" />
          <el-descriptions border :column="1" size="small">
            <el-descriptions-item label="评估结果"><pre>{{ JSON.stringify(detail.assessment, null, 2) }}</pre></el-descriptions-item>
            <el-descriptions-item label="采集诊断"><pre>{{ JSON.stringify(detail.diagnostics, null, 2) }}</pre></el-descriptions-item>
          </el-descriptions>
        </template>
      </div>
    </el-dialog>
  </div>
</template>
<script>
import * as echarts from 'echarts'
import { listPpgCaptures, getPpgCapture } from '@/api/user/ppgCapture'
export default {
  name: 'PpgCaptures',
  props: { userId: { type: [String, Number], default: null } },
  data() { return { open: false, loading: false, error: '', rows: [], total: 0,
    query: { userId: '', pageNum: 1, pageSize: 10 }, detailOpen: false, detailLoading: false, detailError: '', detail: null, channel: 'infrared_samples',
    channels: [{ key: 'infrared_samples', label: '红外PPG' }, { key: 'red_samples', label: '红光PPG' }, { key: 'acceleration_x', label: '加速度X' }, { key: 'acceleration_y', label: '加速度Y' }, { key: 'acceleration_z', label: '加速度Z' }] } },
  beforeDestroy() { this.dispose() },
  methods: {
    openList() { this.query.userId = this.userId || ''; this.query.pageNum = 1; this.open = true; this.load() },
    search() { this.query.pageNum = 1; this.load() },
    async load() {
      if (this.query.userId && !/^[1-9]\d*$/.test(String(this.query.userId))) { this.error = '用户ID必须为正整数'; return }
      this.loading = true; this.error = ''
      try { const r = await listPpgCaptures({ ...this.query, userId: this.query.userId || undefined }); this.rows = r.rows || []; this.total = r.total || 0 }
      catch (_) { this.rows = []; this.total = 0; this.error = 'PPG记录读取失败，请核对后端是否已更新' }
      finally { this.loading = false }
    },
    async view(row) {
      this.dispose(); this.detail = null; this.detailError = ''; this.detailOpen = true; this.detailLoading = true
      try { const r = await getPpgCapture(row.captureId, row.userId); this.detail = r.data; this.channel = 'infrared_samples'; this.$nextTick(this.draw) }
      catch (_) { this.detailError = '该用户的采集详情读取失败' }
      finally { this.detailLoading = false }
    },
    draw() {
      if (!this.detailOpen || !this.detail || !this.$refs.chart) return
      const points = this.detail.source[this.channel] || []
      if (!this._ppgChart) this._ppgChart = echarts.init(this.$refs.chart)
      this._ppgChart.setOption({ animation: false, tooltip: { trigger: 'axis' }, grid: { left: 65, right: 25, bottom: 75 },
        xAxis: { type: 'value', name: '秒' }, yAxis: { type: 'value', scale: true }, dataZoom: [{ type: 'inside' }, { type: 'slider' }],
        series: [{ type: 'line', showSymbol: false, sampling: 'lttb', data: points.map((v, i) => [i / this.detail.sourceHz, v]) }] }, true)
      this._ppgChart.resize()
    },
    dispose() { if (this._ppgChart) { this._ppgChart.dispose(); this._ppgChart = null } },
    download() {
      if (!this.detail) return
      const url = URL.createObjectURL(new Blob([JSON.stringify(this.detail, null, 2)], { type: 'application/json' }))
      const a = document.createElement('a'); a.href = url; a.download = `ppg-user-${this.detail.userId}-${this.detail.captureId}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  }
}
</script>
<style scoped>
.ppg-entry{margin:12px 0}.ppg-tip{margin-left:12px;color:#909399;font-size:12px}pre{white-space:pre-wrap;word-break:break-all;margin:0;max-height:220px;overflow:auto}
</style>
