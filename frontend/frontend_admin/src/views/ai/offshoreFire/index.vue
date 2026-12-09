<template>
  <div class="offshore-page">
    <!-- 顶部：三区协同分级架构总览 + MOSS-Live 全双工语音入口 -->
    <el-card shadow="never" class="arch-banner">
      <div class="banner-head">
        <div>
          <div class="banner-kicker">OFFSHORE CCR · 三区协同边缘视觉安防 + MOSS-LIVE 全双工语音联动</div>
          <h2 class="banner-title">海上平台烟火视觉监测 · 防爆边缘三区协同工作台</h2>
          <p class="banner-sub">
            集成海雾/油污/低照度物理退化仿真、LAB-CLAHE 自适应门控、6 型号轻量化烟火检测、置信度加权 CW-CUSUM 序贯决策与海事 VSAT 窄带回传；支持一键唤出 MOSS-Live 语音指挥官，动嘴即可驱动检测并实时联动图表。
          </p>
        </div>
        <div class="banner-actions">
          <el-button
            :type="voiceState.connected ? 'success' : 'primary'"
            class="voice-cta-btn"
            @click="voiceDockOpen = true"
          >
            <span class="voice-dot" :class="voiceState.connected ? 'live' : 'idle'" />
            {{ voiceState.connected ? 'MOSS-Live 通话中（点击展开）' : '唤出 MOSS-Live 语音指挥官' }}
          </el-button>
        </div>
      </div>

      <div class="zone-flow">
        <div class="zf-node zf1">
          <span class="zf-tag">Zone 1</span>
          <span class="zf-txt">防爆危险区感知（海雾 β / 油污 σ / 低照度 γ）</span>
        </div>
        <span class="zf-arrow">→</span>
        <div class="zf-node zf2">
          <span class="zf-tag">Zone 2</span>
          <span class="zf-txt">纯CPU边缘节点（CLAHE门控 + 6模型 + CW-CUSUM）</span>
        </div>
        <span class="zf-arrow">→</span>
        <div class="zf-node zf3">
          <span class="zf-tag">Zone 3</span>
          <span class="zf-txt">CCR/ROC 窄带回传（≤20 kbps）+ MOSS-Live 语音复核</span>
        </div>
      </div>
    </el-card>

    <!-- 嵌入式 MOSS-Live 全双工语音指挥官抽屉 -->
    <MossLiveVoiceDock
      v-model="voiceDockOpen"
      @status-change="(s) => Object.assign(voiceState, s)"
      @tool-sync="onVoiceToolSync"
    />

    <el-row :gutter="16" class="main-grid">
      <!-- 左侧：三区参数与资产配置 -->
      <el-col :xs="24" :lg="8">
        <el-card shadow="never" class="panel-card">
          <template #header>
            <div class="card-hd">
              <span>三区协同参数配置</span>
              <el-tag size="small" type="success">{{ readyModelCount }}/6 模型就绪 · {{ readyVideoCount }}/6 视频就绪</el-tag>
            </div>
          </template>

          <el-form label-position="top" size="small">
            <!-- Zone 1 -->
            <div class="zone-divider z1">Zone 1 · 防爆危险区视频源与恶劣海况退化</div>
            <el-form-item label="本地测试视频（backend/uploads/offshore_fire/videos）">
              <el-select v-model="form.videoKey" style="width: 100%" placeholder="选择内置测试视频">
                <el-option
                  v-for="v in assets.videos"
                  :key="v.key"
                  :label="`${v.name} (${v.frames}帧 · ${v.resolution})`"
                  :value="v.key"
                  :disabled="!v.exists"
                >
                  <div class="opt-row">
                    <span>{{ v.name }}</span>
                    <el-tag size="small" :type="v.category === 'positive' ? 'danger' : 'info'">
                      {{ v.category === 'positive' ? '烟火正样本' : '干扰负样本' }}
                    </el-tag>
                  </div>
                </el-option>
              </el-select>
            </el-form-item>

            <el-form-item label="或上传自定义视频文件（可选，优先于内置视频）">
              <el-upload
                :auto-upload="false"
                :limit="1"
                accept="video/*"
                :on-change="onFileChange"
                :on-remove="() => (uploadFile = null)"
              >
                <el-button size="small">选择本地 MP4 视频</el-button>
              </el-upload>
            </el-form-item>

            <el-form-item label="一键海况退化场景预设">
              <div class="weather-chips">
                <el-button size="small" plain @click="applyWeather('clean')">晴朗基准</el-button>
                <el-button size="small" type="primary" plain @click="applyWeather('fog')">浓海雾 β=0.8</el-button>
                <el-button size="small" type="warning" plain @click="applyWeather('blur')">油污模糊 σ=3.0</el-button>
                <el-button size="small" type="info" plain @click="applyWeather('night')">夜间低照度 γ=2.6</el-button>
              </div>
            </el-form-item>

            <el-form-item :label="`海雾/盐雾散射系数 β = ${form.fogBeta.toFixed(1)}（Koschmieder 模型）`">
              <el-slider v-model="form.fogBeta" :min="0" :max="1.2" :step="0.2" show-stops />
            </el-form-item>
            <el-form-item :label="`镜面油污/水膜高斯模糊 σ = ${form.blurSigma.toFixed(1)} px`">
              <el-slider v-model="form.blurSigma" :min="0" :max="5.0" :step="0.5" />
            </el-form-item>
            <el-form-item :label="`夜间低照度伽马衰减 γ = ${form.lowGamma.toFixed(1)}`">
              <el-slider v-model="form.lowGamma" :min="1.0" :max="3.5" :step="0.2" />
            </el-form-item>

            <!-- Zone 2 -->
            <div class="zone-divider z2">Zone 2 · 防爆边缘节点推理与风险校准决策</div>
            <el-form-item label="轻量化烟火检测模型（backend/uploads/models）">
              <el-select v-model="form.modelCode" style="width: 100%">
                <el-option
                  v-for="m in assets.models"
                  :key="m.code"
                  :label="`${m.label} [${m.format} · ${m.sizeMB}MB]`"
                  :value="m.code"
                  :disabled="!m.exists"
                />
              </el-select>
              <div v-if="selectedModel" class="model-hint">{{ selectedModel.notes }}</div>
            </el-form-item>

            <el-form-item label="非对称风险分区预设">
              <el-radio-group v-model="selectedPreset" @change="applyPreset" size="small">
                <el-radio-button v-for="p in assets.riskPresets" :key="p.id" :value="p.id">
                  {{ p.id === 'zone1_critical' ? 'Zone1高危' : p.id === 'zone1_balanced' ? 'Zone1推荐' : 'Zone2甲板' }}
                </el-radio-button>
              </el-radio-group>
            </el-form-item>

            <el-row :gutter="10">
              <el-col :span="12">
                <el-form-item label="LAB-CLAHE 增强门控">
                  <el-select v-model="form.claheMode" style="width: 100%">
                    <el-option label="自动退化门控 (auto)" value="auto" />
                    <el-option label="强制开启 (always)" value="always" />
                    <el-option label="关闭 (off)" value="off" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="最大抽样帧数 (5帧/s)">
                  <el-input-number v-model="form.maxFrames" :min="15" :max="100" :step="5" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>

            <el-row :gutter="10">
              <el-col :span="12">
                <el-form-item label="CW-CUSUM 阈值 h*">
                  <el-input-number v-model="form.cusumH" :min="2.0" :max="9.5" :step="0.5" :precision="1" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="对比基线：二值 N 帧">
                  <el-input-number v-model="form.binaryN" :min="1" :max="8" :step="1" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>

            <el-row :gutter="10">
              <el-col :span="12">
                <el-form-item label="空间面积脉动过滤">
                  <el-switch v-model="form.enableDynamicFilter" active-text="开启" inactive-text="关闭" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="最小脉动率 δA">
                  <el-input-number v-model="form.areaPulseMin" :min="0.01" :max="0.2" :step="0.01" :precision="2" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>

            <div class="action-bar">
              <el-button type="primary" :loading="running" @click="runAnalysis" style="flex: 1">
                运行三区协同全流程分析
              </el-button>
              <el-button :loading="previewing" @click="runPreview">单帧退化/增强预览</el-button>
            </div>
          </el-form>
        </el-card>
      </el-col>

      <!-- 右侧：实时结果工作台 -->
      <el-col :xs="24" :lg="16">
        <el-card shadow="never" class="panel-card">
          <el-tabs v-model="activeTab">
            <!-- Tab 1: 实时分析与 CW-CUSUM 曲线 -->
            <el-tab-pane label="三区协同实时分析与 CW-CUSUM 决策" name="live">
              <!-- 单帧退化/CLAHE 即时预览区 -->
              <div v-if="preview" class="preview-strip">
                <div class="strip-head">
                  <span>单帧退化与 LAB-CLAHE 增强对比（帧 #{{ preview.frameIndex }} · 对比度 {{ preview.quality.contrast }} · 清晰度 {{ preview.quality.sharpness }}）</span>
                  <el-tag size="small" :type="preview.quality.lensFouled ? 'warning' : 'success'">
                    {{ preview.quality.lensFouled ? '镜面油污模糊预警（建议联动雨刷）' : '视窗清晰度正常' }}
                  </el-tag>
                </div>
                <el-row :gutter="10">
                  <el-col :span="8">
                    <div class="img-box">
                      <img :src="preview.clean.image" />
                      <div class="img-cap">原始清晰 · 置信度 {{ (preview.clean.maxConf * 100).toFixed(1) }}%</div>
                    </div>
                  </el-col>
                  <el-col :span="8">
                    <div class="img-box">
                      <img :src="preview.degraded.image" />
                      <div class="img-cap">海况退化 · 置信度 {{ (preview.degraded.maxConf * 100).toFixed(1) }}%</div>
                    </div>
                  </el-col>
                  <el-col :span="8">
                    <div class="img-box">
                      <img :src="preview.enhanced.image" />
                      <div class="img-cap">LAB-CLAHE ({{ preview.claheMs }}ms) · {{ (preview.enhanced.maxConf * 100).toFixed(1) }}%</div>
                    </div>
                  </el-col>
                </el-row>
              </div>

              <!-- 全流程分析 KPI -->
              <template v-if="analysis">
                <el-row :gutter="10" class="kpi-row">
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val" :class="analysis.summary.cusumAlarms > 0 ? 'txt-danger' : 'txt-ok'">
                        {{ analysis.summary.cusumAlarms }} 次
                      </div>
                      <div class="kpi-lbl">CW-CUSUM 告警<br />首报 {{ analysis.summary.firstCusumSec ?? '—' }}s</div>
                    </div>
                  </el-col>
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val">{{ analysis.summary.binaryAlarms }} 次</div>
                      <div class="kpi-lbl">二值 N={{ form.binaryN }} 对比<br />首报 {{ analysis.summary.firstBinarySec ?? '—' }}s</div>
                    </div>
                  </el-col>
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val">{{ analysis.summary.medianInferMs }} ms</div>
                      <div class="kpi-lbl">纯CPU中位时延<br />{{ analysis.summary.effectiveFps }} 帧/s</div>
                    </div>
                  </el-col>
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val">{{ analysis.summary.claheTriggeredFrames }}/{{ analysis.summary.processedFrames }}</div>
                      <div class="kpi-lbl">CLAHE门控触发<br />中位 {{ analysis.summary.medianClaheMs }} ms</div>
                    </div>
                  </el-col>
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val" :class="analysis.summary.vsatBudgetOk ? 'txt-ok' : 'txt-warn'">
                        {{ analysis.summary.estimatedKbps }} kbps
                      </div>
                      <div class="kpi-lbl">VSAT窄带回传<br />预算 ≤20 kbps</div>
                    </div>
                  </el-col>
                  <el-col :span="4">
                    <div class="kpi-card">
                      <div class="kpi-val">{{ analysis.summary.dynamicSuppressed }} 次</div>
                      <div class="kpi-lbl">动态脉动过滤<br />静态干扰抑制</div>
                    </div>
                  </el-col>
                </el-row>

                <!-- 5 步三区协同流水线执行轨迹 -->
                <div class="trace-box">
                  <div v-for="(st, i) in analysis.pipelineSteps" :key="i" class="trace-item">
                    <el-tag size="small" :type="st.status === 'alarm' ? 'danger' : st.status === 'warning' ? 'warning' : 'success'">
                      {{ st.zone }}
                    </el-tag>
                    <strong class="trace-title">{{ st.step }}</strong>
                    <span class="trace-detail">{{ st.detail }}</span>
                  </div>
                </div>

                <!-- ECharts 时序图 -->
                <div ref="chartRef" class="cusum-chart" />

                <!-- 过程对比帧 -->
                <div v-if="analysis.sampleCompare" class="preview-strip" style="margin-top: 12px">
                  <div class="strip-head">
                    <span>过程抽样三联帧（帧 #{{ analysis.sampleCompare.frameIdx }}）：原始 → 海况退化 → 边缘增强检测</span>
                  </div>
                  <el-row :gutter="10">
                    <el-col :span="8"><div class="img-box"><img :src="analysis.sampleCompare.clean" /><div class="img-cap">原始帧</div></div></el-col>
                    <el-col :span="8"><div class="img-box"><img :src="analysis.sampleCompare.degraded" /><div class="img-cap">退化帧</div></div></el-col>
                    <el-col :span="8"><div class="img-box"><img :src="analysis.sampleCompare.processed" /><div class="img-cap">边缘处理与检测结果</div></div></el-col>
                  </el-row>
                </div>
              </template>

              <el-empty v-else-if="!preview" description="选择左侧本地模型与测试视频，点击“运行三区协同全流程分析”或“单帧退化/增强预览”" />
            </el-tab-pane>

            <!-- Tab 2: Zone 3 窄带事件回传包与 CCR/ROC 复核闭环 -->
            <el-tab-pane :label="`Zone 3 窄带证据包与CCR复核 (${analysis?.telemetry?.length || 0})`" name="zone3">
              <div v-if="analysis && analysis.telemetry.length">
                <el-row :gutter="12">
                  <el-col v-for="pkt in analysis.telemetry" :key="pkt.packetId" :xs="24" :md="12" style="margin-bottom: 12px">
                    <el-card shadow="hover" class="pkt-card">
                      <div class="pkt-hd">
                        <el-tag type="danger" size="small">{{ pkt.packetId }} · t={{ pkt.timestampSec }}s</el-tag>
                        <span class="pkt-size">窄带负载 {{ pkt.payloadKB }} KB</span>
                      </div>
                      <img :src="pkt.evidenceImage" class="pkt-img" />
                      <div class="pkt-meta">
                        模型 {{ pkt.modelCode }} · 置信度 {{ (pkt.maxConf * 100).toFixed(1) }}% · CUSUM S={{ pkt.cusumS }} · 面积脉动 {{ (pkt.areaPulse * 100).toFixed(1) }}%
                      </div>
                      <div class="pkt-actions">
                        <el-button size="small" type="danger" plain @click="submitFeedback('confirm_fire', pkt)">确认真实火险</el-button>
                        <el-button size="small" type="warning" plain @click="submitFeedback('false_alarm', pkt)">标记误报并回灌</el-button>
                      </div>
                    </el-card>
                  </el-col>
                </el-row>
              </div>
              <el-empty v-else description="本次分析未触发火险窄带回传包（若选择负样本干扰视频，0 告警即为理想抗干扰结果）" />

              <el-divider content-position="left">CCR / ROC 值班复核与阈值回灌台账</el-divider>
              <el-table :data="feedbackList" size="small" stripe max-height="220">
                <el-table-column prop="timestamp" label="时间" width="160" />
                <el-table-column prop="verdict" label="复核结论" width="110">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.verdict === 'confirm_fire' ? 'danger' : 'warning'">
                      {{ row.verdict === 'confirm_fire' ? '确认火险' : '误报回灌' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="modelCode" label="模型" width="70" />
                <el-table-column prop="videoName" label="场景/视频" min-width="150" />
                <el-table-column label="阈值建议" width="120">
                  <template #default="{ row }">h*={{ row.cusumH }} → {{ row.suggestedH }}</template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <!-- Tab 3: 论文 6 模型基准与本地资产清单 -->
            <el-tab-pane label="6 模型基准与本地测试资产" name="benchmark">
              <div class="bench-section-title">1. 已集成的 6 个本地轻量化烟火检测模型（backend/uploads/models）</div>
              <el-table :data="benchmarkModelRows" size="small" stripe border>
                <el-table-column prop="code" label="编号" width="60" />
                <el-table-column prop="name" label="模型" width="130" />
                <el-table-column prop="format" label="格式" width="75" />
                <el-table-column prop="domain" label="训练域" width="100" />
                <el-table-column prop="recall" label="召回率" width="75" />
                <el-table-column prop="fpr" label="误报率" width="75" />
                <el-table-column prop="f1" label="F1" width="70" />
                <el-table-column prop="auc" label="AUC" width="75" />
                <el-table-column prop="latency" label="CPU时延" width="90" />
                <el-table-column label="本地状态" width="80">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.exists ? 'success' : 'danger'">{{ row.exists ? '已就绪' : '缺失' }}</el-tag>
                  </template>
                </el-table-column>
              </el-table>

              <div class="bench-section-title" style="margin-top: 14px">2. 已集成的 6 段本地测试视频（backend/uploads/offshore_fire/videos）</div>
              <el-table :data="assets.videos" size="small" stripe border>
                <el-table-column prop="name" label="测试视频" min-width="180" />
                <el-table-column prop="scene" label="模拟场景" min-width="180" />
                <el-table-column prop="resolution" label="分辨率" width="95" />
                <el-table-column prop="frames" label="总帧数" width="75" />
                <el-table-column prop="sizeMB" label="大小(MB)" width="85" />
                <el-table-column label="本地状态" width="80">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.exists ? 'success' : 'danger'">{{ row.exists ? '已就绪' : '缺失' }}</el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts'
import { offshoreFireApi } from '../../../api/offshoreFire'
import MossLiveVoiceDock from '../../../components/MossLiveVoiceDock.vue'

const activeTab = ref('live')
const voiceDockOpen = ref(false)
const voiceState = reactive({ connected: false, connecting: false })
const running = ref(false)
const previewing = ref(false)
const uploadFile = ref(null)
const preview = ref(null)
const analysis = ref(null)
const feedbackList = ref([])
const chartRef = ref(null)
let chartInst = null

const assets = reactive({
  models: [],
  videos: [],
  benchmark: null,
  riskPresets: [],
})

const selectedPreset = ref('zone1_balanced')
const form = reactive({
  videoKey: 'pos_factory_fire',
  modelCode: 'F4',
  fogBeta: 0.8,
  blurSigma: 0.0,
  lowGamma: 1.0,
  claheMode: 'auto',
  cusumH: 5.5,
  binaryN: 3,
  cooldownSec: 30,
  confOp: 0.35,
  enableDynamicFilter: true,
  areaPulseMin: 0.04,
  sampleFps: 5,
  maxFrames: 40,
})

const readyModelCount = computed(() => assets.models.filter((m) => m.exists).length)
const readyVideoCount = computed(() => assets.videos.filter((v) => v.exists).length)
const selectedModel = computed(() => assets.models.find((m) => m.code === form.modelCode))

const benchmarkModelRows = computed(() => {
  const bm = assets.benchmark?.exp1_benchmark || {}
  return assets.models.map((m) => {
    const b = bm[m.code]
    return {
      code: m.code,
      name: m.name,
      format: m.format,
      domain: m.domain,
      exists: m.exists,
      recall: b ? `${(b.recall * 100).toFixed(1)}%` : '—',
      fpr: b ? `${(b.fpr * 100).toFixed(1)}%` : '—',
      f1: b ? `${(b.f1 * 100).toFixed(1)}%` : '—',
      auc: b ? b.roc_auc.toFixed(4) : '—',
      latency: b ? `${b.median_ms}ms` : '—',
    }
  })
})

function onFileChange(file) {
  uploadFile.value = file?.raw || null
}

function applyPreset(presetId) {
  const p = assets.riskPresets.find((x) => x.id === presetId)
  if (!p) return
  form.cusumH = p.cusumH
  form.binaryN = p.binaryN
  form.cooldownSec = p.cooldownSec
}

function applyWeather(kind) {
  if (kind === 'clean') {
    form.fogBeta = 0.0; form.blurSigma = 0.0; form.lowGamma = 1.0
  } else if (kind === 'fog') {
    form.fogBeta = 0.8; form.blurSigma = 0.0; form.lowGamma = 1.0; form.claheMode = 'auto'
  } else if (kind === 'blur') {
    form.fogBeta = 0.0; form.blurSigma = 3.0; form.lowGamma = 1.0
  } else if (kind === 'night') {
    form.fogBeta = 0.0; form.blurSigma = 0.0; form.lowGamma = 2.6; form.claheMode = 'auto'
  }
}

async function onVoiceToolSync(payload) {
  if (!payload) return
  if (payload.tool === 'run_offshore_fire_check' && payload.uiSync) {
    const a = payload.arguments || {}
    if (a.video_key) form.videoKey = a.video_key
    if (a.model_code) form.modelCode = a.model_code
    if (a.fog_beta !== undefined) form.fogBeta = Number(a.fog_beta)
    if (a.clahe_mode) form.claheMode = a.clahe_mode
    analysis.value = payload.uiSync
    activeTab.value = 'live'
    await nextTick()
    renderChart()
    ElMessage.success('MOSS-Live 语音检测指令已同步刷新主画面图表与证据包！')
  } else if (payload.tool === 'record_offshore_alarm_feedback' && payload.result?.entry) {
    feedbackList.value.unshift(payload.result.entry)
    activeTab.value = 'zone3'
    ElMessage.success('MOSS-Live 语音复核记录已同步入库！')
  }
}

async function loadAssets() {
  try {
    const res = await offshoreFireApi.assets()
    const d = res?.data || res
    assets.models = d.models || []
    assets.videos = d.videos || []
    assets.benchmark = d.benchmark || null
    assets.riskPresets = d.riskPresets || []
    feedbackList.value = d.feedbackHistory || []
  } catch (e) {
    ElMessage.error(e?.message || '加载海上平台本地模型与视频资产失败')
  }
}

async function runPreview() {
  previewing.value = true
  try {
    const res = await offshoreFireApi.previewDegradation({
      videoKey: form.videoKey,
      modelCode: form.modelCode,
      fogBeta: form.fogBeta,
      blurSigma: form.blurSigma,
      lowGamma: form.lowGamma,
      confOp: form.confOp,
    })
    preview.value = res?.data || res
    activeTab.value = 'live'
  } catch (e) {
    ElMessage.error(e?.message || '单帧预览失败')
  } finally {
    previewing.value = false
  }
}

async function runAnalysis() {
  running.value = true
  try {
    let res
    if (uploadFile.value) {
      const fd = new FormData()
      fd.append('file', uploadFile.value)
      Object.entries(form).forEach(([k, v]) => fd.append(k, String(v)))
      res = await offshoreFireApi.analyzeUpload(fd)
    } else {
      res = await offshoreFireApi.analyzeJson({ ...form })
    }
    analysis.value = res?.data || res
    activeTab.value = 'live'
    await nextTick()
    renderChart()
    ElMessage.success(`分析完成（耗时 ${analysis.value.summary.wallSec}s）`)
  } catch (e) {
    ElMessage.error(e?.message || '三区协同监测分析失败')
  } finally {
    running.value = false
  }
}

function renderChart() {
  if (!chartRef.value || !analysis.value?.timeline?.length) return
  if (!chartInst) {
    chartInst = echarts.init(chartRef.value)
  }
  const tl = analysis.value.timeline
  const xs = tl.map((r) => `${r.timeSec}s`)
  const confs = tl.map((r) => +(r.maxConf * 100).toFixed(1))
  const cusums = tl.map((r) => r.cusumS)
  const alarmPts = tl
    .filter((r) => r.cusumAlarm)
    .map((r) => ({ name: 'CW-CUSUM告警', xAxis: `${r.timeSec}s`, yAxis: r.cusumS }))

  chartInst.setOption({
    title: { text: '逐帧检测置信度 c_t 与 CW-CUSUM 累积证据 S_t 时序演化', left: 'center', textStyle: { fontSize: 13 } },
    tooltip: { trigger: 'axis' },
    legend: { bottom: 0, data: ['单帧置信度 (%)', 'CW-CUSUM 累积证据 S_t'] },
    grid: { left: 48, right: 48, top: 38, bottom: 42 },
    xAxis: { type: 'category', data: xs },
    yAxis: [
      { type: 'value', name: '置信度 %', min: 0, max: 100 },
      { type: 'value', name: 'CUSUM S_t', min: 0 },
    ],
    series: [
      {
        name: '单帧置信度 (%)',
        type: 'bar',
        yAxisIndex: 0,
        data: confs,
        itemStyle: { color: 'rgba(2, 132, 199, 0.35)' },
      },
      {
        name: 'CW-CUSUM 累积证据 S_t',
        type: 'line',
        yAxisIndex: 1,
        smooth: false,
        data: cusums,
        lineStyle: { color: '#D97706', width: 2.2 },
        itemStyle: { color: '#D97706' },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: '#DC2626', type: 'dashed' },
          data: [{ yAxis: form.cusumH, name: `阈值 h*=${form.cusumH}` }],
        },
        markPoint: {
          symbolSize: 42,
          itemStyle: { color: '#DC2626' },
          data: alarmPts,
        },
      },
    ],
  })
}

async function submitFeedback(verdict, pkt) {
  try {
    const res = await offshoreFireApi.feedback({
      verdict,
      modelCode: pkt.modelCode,
      videoName: analysis.value?.summary?.videoName || form.videoKey,
      cusumH: form.cusumH,
      note: `packet=${pkt.packetId}, conf=${pkt.maxConf}, S=${pkt.cusumS}`,
    })
    const item = res?.data || res
    feedbackList.value.unshift(item)
    ElMessage.success(verdict === 'confirm_fire' ? '已确认真实火险并归档' : `已标记误报回灌，建议阈值 h*=${item.suggestedH}`)
  } catch (e) {
    ElMessage.error(e?.message || '提交反馈失败')
  }
}

const onResize = () => chartInst?.resize()
onMounted(() => {
  loadAssets()
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chartInst?.dispose()
})
</script>

<style scoped>
.offshore-page { padding: 14px; display: flex; flex-direction: column; gap: 14px; background: #f1f5f9; min-height: calc(100vh - 84px); }
.arch-banner { background: linear-gradient(135deg, #0b132b 0%, #1c2541 55%, #0f4c5c 100%); color: #fff; border: none; border-radius: 12px; }
.banner-head { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px; }
.banner-kicker { font-size: 10.5px; letter-spacing: 1px; color: #38bdf8; font-weight: 700; margin-bottom: 4px; }
.banner-title { margin: 0 0 6px; font-size: 19px; font-weight: 700; color: #f8fafc; }
.banner-sub { margin: 0; font-size: 12.5px; color: #cbd5e1; max-width: 780px; line-height: 1.55; }
.banner-actions { display: flex; align-items: center; gap: 8px; }
.voice-cta-btn { border-radius: 20px; font-weight: 600; padding: 10px 18px; box-shadow: 0 4px 14px rgba(2, 132, 199, 0.35); }
.voice-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 7px; }
.voice-dot.idle { background: #e2e8f0; }
.voice-dot.live { background: #4ade80; box-shadow: 0 0 0 4px rgba(74, 222, 128, 0.35); }
.zone-flow { display: flex; align-items: center; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
.zf-node { display: flex; align-items: center; gap: 6px; padding: 6px 10px; border-radius: 8px; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.14); font-size: 11.5px; color: #e2e8f0; }
.zf-tag { font-weight: 700; font-size: 10.5px; padding: 1px 6px; border-radius: 4px; background: rgba(56, 189, 248, 0.22); color: #7dd3fc; }
.zf-node.zf2 .zf-tag { background: rgba(16, 185, 129, 0.22); color: #6ee7b7; }
.zf-node.zf3 .zf-tag { background: rgba(244, 63, 94, 0.24); color: #fda4af; }
.zf-arrow { color: #64748b; font-weight: 700; }
.panel-card { border-radius: 10px; border: 1px solid #e2e8f0; }
.weather-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.card-hd { display: flex; justify-content: space-between; align-items: center; font-weight: 600; }
.zone-divider { font-size: 12px; font-weight: 700; padding: 5px 10px; border-radius: 4px; margin: 4px 0 10px; }
.zone-divider.z1 { background: #f1f5f9; color: #334155; border-left: 3px solid #64748b; }
.zone-divider.z2 { background: #eff6ff; color: #1d4ed8; border-left: 3px solid #2563eb; }
.opt-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.model-hint { font-size: 11.5px; color: #64748b; margin-top: 4px; line-height: 1.45; }
.action-bar { display: flex; gap: 8px; margin-top: 8px; }
.kpi-row { margin-bottom: 12px; }
.kpi-card { background: #fff; border: 1px solid #e2e8f0; border-top: 3px solid #0284c7; border-radius: 8px; padding: 10px 8px; text-align: center; transition: transform 0.15s, box-shadow 0.15s; }
.kpi-card:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06); }
.kpi-val { font-size: 16px; font-weight: 700; color: #0f172a; }
.kpi-val.txt-danger { color: #dc2626; }
.kpi-val.txt-ok { color: #059669; }
.kpi-val.txt-warn { color: #d97706; }
.kpi-lbl { font-size: 11px; color: #64748b; margin-top: 4px; line-height: 1.35; }
.trace-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; display: flex; flex-direction: column; gap: 6px; }
.trace-item { display: flex; align-items: center; gap: 8px; font-size: 12px; flex-wrap: wrap; }
.trace-title { color: #0f172a; }
.trace-detail { color: #475569; }
.cusum-chart { width: 100%; height: 270px; }
.preview-strip { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; margin-bottom: 12px; }
.strip-head { display: flex; justify-content: space-between; align-items: center; font-size: 12px; font-weight: 600; color: #334155; margin-bottom: 8px; }
.img-box { border: 1px solid #cbd5e1; border-radius: 6px; overflow: hidden; background: #0f172a; }
.img-box img { width: 100%; height: 150px; object-fit: cover; display: block; }
.img-cap { font-size: 11px; color: #e2e8f0; text-align: center; padding: 4px; background: #1e293b; }
.pkt-card { border-radius: 8px; }
.pkt-hd { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.pkt-size { font-size: 12px; color: #64748b; }
.pkt-img { width: 100%; height: 160px; object-fit: cover; border-radius: 6px; margin-bottom: 6px; }
.pkt-meta { font-size: 12px; color: #334155; margin-bottom: 8px; }
.pkt-actions { display: flex; gap: 8px; }
.bench-section-title { font-size: 13px; font-weight: 700; color: #0f172a; margin-bottom: 8px; }
</style>
