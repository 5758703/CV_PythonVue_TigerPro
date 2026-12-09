<template>
  <div class="moss-page">
    <el-card shadow="never" class="moss-banner">
      <div class="banner-row">
        <div>
          <h2 class="banner-title">MOSS-Live 全双工实时音视频交互 · Tiger AI 语音指挥官</h2>
          <p class="banner-sub">
            服务端代理直连 <code>wss://api.mosi.cn/v1/realtime</code>（API Key 保存在后端），支持 16kHz/48kHz 全双工语音对话、随时语义打断，并把本平台海上烟火三区监测等 4 项能力直接注册为 MOSS-Live 前台与异步工具。
          </p>
        </div>
        <div class="status-pills">
          <el-button size="small" type="primary" plain @click="$router.push('/ai/offshore-fire')">
            前往海上平台烟火联动大屏 →
          </el-button>
          <el-tag :type="cfg.configured ? 'success' : 'danger'" effect="dark">
            {{ cfg.configured ? `API Key 已配置 (${cfg.apiKeyMasked})` : '未配置 MOSS_API_KEY' }}
          </el-tag>
          <el-tag :type="connected ? 'success' : connecting ? 'warning' : 'info'" effect="dark">
            {{ connected ? `通话中 · ${formatDur(callSeconds)}` : connecting ? connectStage : '待机未通话（按需建连计费）' }}
          </el-tag>
        </div>
      </div>
    </el-card>

    <el-row :gutter="16">
      <!-- 左侧：会话控制与平台工具 -->
      <el-col :xs="24" :lg="8">
        <el-card shadow="never">
          <template #header>
            <div class="card-hd">
              <span>实时会话控制</span>
              <el-button size="small" :loading="testing" @click="runDiagnostic">协议连通性体检</el-button>
            </div>
          </template>

          <el-form label-position="top" size="small">
            <el-form-item label="模型版本（支持 1.0 / 1.1 一键切换）">
              <el-select v-model="form.model" :disabled="connected" filterable allow-create style="width: 100%">
                <el-option label="moss-live-1.0（稳定版）" value="moss-live-1.0" />
                <el-option label="moss-live-1.1（新版·限免至12/20）" value="moss-live-1.1" />
              </el-select>
            </el-form-item>
            <el-form-item label="播报音色（通话中支持热切换）">
              <el-select v-model="form.voiceId" style="width: 100%" @change="onVoiceChange">
                <el-option v-for="v in cfg.voices" :key="v.id" :label="v.name" :value="v.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="注册 Tiger AI 平台工具（sync + async_query + async_effect）">
              <el-switch v-model="form.enableTools" :disabled="connected" active-text="启用 4 项平台工具" inactive-text="纯聊天模式" />
            </el-form-item>
            <el-form-item label="助手人设 Prompt">
              <el-input v-model="form.personaPrompt" type="textarea" :rows="4" :disabled="connected" />
            </el-form-item>

            <div class="btn-row">
              <el-button v-if="!connected" type="primary" :loading="connecting" @click="startCall" style="flex: 1">
                开始全双工语音通话
              </el-button>
              <el-button v-else type="danger" @click="stopCall" style="flex: 1">
                挂断并结算会话
              </el-button>
            </div>
          </el-form>

          <el-divider content-position="left">已接入的 4 项平台工具（支持点按直测）</el-divider>
          <div v-for="t in cfg.tools" :key="t.name" class="tool-item">
            <div class="tool-hd">
              <code>{{ t.name }}</code>
              <div style="display: flex; align-items: center; gap: 6px">
                <el-tag size="small" :type="t.execution_mode === 'sync' ? 'info' : t.execution_mode === 'async_query' ? 'warning' : 'danger'">
                  {{ t.execution_mode }}
                </el-tag>
                <el-button size="small" link type="primary" :loading="toolRunning === t.name" @click="quickTestTool(t.name)">直测</el-button>
              </div>
            </div>
            <div class="tool-desc">{{ t.description }}</div>
          </div>
        </el-card>
      </el-col>

      <!-- 右侧：实时字幕、工具执行与体检报告 -->
      <el-col :xs="24" :lg="16">
        <el-card shadow="never">
          <el-tabs v-model="activeTab">
            <el-tab-pane label="实时字幕与工具协同日志" name="chat">
              <div class="chat-box">
                <div v-for="(m, idx) in messages" :key="idx" class="msg-item" :class="m.role">
                  <div class="msg-meta">
                    <el-tag size="small" :type="m.role === 'user' ? 'primary' : m.role === 'tool' ? 'warning' : 'success'">
                      {{ m.role === 'user' ? '我（语音）' : m.role === 'tool' ? '平台工具调用' : 'MOSS-Live' }}
                    </el-tag>
                    <span class="msg-time">{{ m.time }}</span>
                    <el-tag v-if="m.interrupted" size="small" type="danger">已打断</el-tag>
                  </div>
                  <div class="msg-text">{{ m.text }}</div>
                </div>
                <el-empty v-if="!messages.length" description="点击左侧「开始全双工语音通话」即可边听边说、随时打断，并口头指令调用海上平台烟火检测工具" />
              </div>

              <div v-if="diagResult" class="diag-box">
                <div class="diag-title">
                  <span>最新协议连通性体检（总耗时 {{ diagResult.totalMs }} ms）</span>
                  <el-tag size="small" :type="diagResult.ok ? 'success' : 'danger'">{{ diagResult.ok ? '全部通过' : '存在异常' }}</el-tag>
                </div>
                <el-table :data="diagResult.steps" size="small" border>
                  <el-table-column prop="step" label="协议阶段" width="150" />
                  <el-table-column label="状态" width="80">
                    <template #default="{ row }">
                      <el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? 'OK' : 'FAIL' }}</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="ms" label="耗时(ms)" width="95" />
                  <el-table-column label="返回详情">
                    <template #default="{ row }">
                      <span>{{ row.sessionId || row.negotiatedCodec || (row.toolsCount !== undefined ? `已注册 ${row.toolsCount} 个工具` : row.voiceId || row.detail || row.error || '—') }}</span>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </el-tab-pane>

            <el-tab-pane label="API 实测报告（Case 1-4）" name="report">
              <div v-if="cfg.savedReport">
                <el-alert
                  :title="`实测模型：${cfg.savedReport.model} · 测试时间：${cfg.savedReport.testedAt}`"
                  type="success"
                  :closable="false"
                  style="margin-bottom: 12px"
                />
                <el-table :data="cfg.savedReport.cases || []" size="small" border stripe>
                  <el-table-column prop="id" label="Case" width="80" />
                  <el-table-column prop="name" label="测试场景" width="180" />
                  <el-table-column label="结果" width="80">
                    <template #default="{ row }">
                      <el-tag size="small" :type="row.passed ? 'success' : 'danger'">{{ row.passed ? '通过' : '失败' }}</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="summary" label="实测关键数据与观察" />
                </el-table>
              </div>
              <el-empty v-else description="暂无保存的自动化 API 实测报告" />
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { mossLiveApi } from '../../../api/mossLive'

const activeTab = ref('chat')
const testing = ref(false)
const connecting = ref(false)
const connectStage = ref('正在连接...')
const toolRunning = ref('')
const connected = ref(false)
const callSeconds = ref(0)
let connectTimer = null
let callTimer = null

function formatDur(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, '0')
  const s = String(sec % 60).padStart(2, '0')
  return `${m}:${s}`
}
const sessionId = ref('')
const diagResult = ref(null)
const messages = ref([])

const cfg = reactive({
  configured: false,
  apiKeyMasked: '',
  model: 'moss-live-1.0',
  voices: [],
  tools: [],
  savedReport: null,
})

const form = reactive({
  model: 'moss-live-1.0',
  voiceId: '',
  enableTools: true,
  personaPrompt: '',
})

let ws = null
let mediaStream = null
let captureCtx = null
let processor = null
let playCtx = null
let nextPlayTime = 0
let activeSources = []
let lastAudioCtx = null

function nowStr() {
  return new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

function upsertMsg(role, text, key, extra = {}) {
  const idx = messages.value.findIndex((m) => m.key === key)
  if (idx >= 0) {
    messages.value[idx] = { ...messages.value[idx], text, ...extra }
  } else {
    messages.value.push({ role, text, key, time: nowStr(), ...extra })
  }
}

async function loadConfig() {
  try {
    const res = await mossLiveApi.config()
    const d = res?.data || res
    cfg.configured = d.configured
    cfg.apiKeyMasked = d.apiKeyMasked
    cfg.model = d.model
    cfg.voices = d.voices || []
    cfg.tools = d.tools || []
    cfg.savedReport = d.savedReport || null
    form.model = d.model || 'moss-live-1.0'
    form.voiceId = cfg.voices[0]?.id || ''
    form.personaPrompt = d.persona?.prompt || ''
  } catch (e) {
    ElMessage.error(e?.message || '加载 MOSS-Live 配置失败')
  }
}

async function runDiagnostic() {
  testing.value = true
  try {
    const res = await mossLiveApi.testConnection({
      model: form.model,
      voiceId: form.voiceId,
      enableTools: form.enableTools,
      negotiateVideo: true,
    })
    diagResult.value = res?.data || res
    ElMessage.success(`MOSS-Live 协议体检通过（${diagResult.value.totalMs} ms）`)
  } catch (e) {
    ElMessage.error(e?.message || '协议体检失败')
  } finally {
    testing.value = false
  }
}

function flushPlayback() {
  activeSources.forEach((s) => {
    try { s.stop() } catch { /* ignore */ }
  })
  activeSources = []
  if (playCtx) nextPlayTime = playCtx.currentTime
}

function playPcm48k(arrayBuffer, meta) {
  if (!playCtx) playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 48000 })
  const int16 = new Int16Array(arrayBuffer)
  const float32 = new Float32Array(int16.length)
  for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 32768.0
  const buf = playCtx.createBuffer(1, float32.length, 48000)
  buf.getChannelData(0).set(float32)
  const src = playCtx.createBufferSource()
  src.buffer = buf
  src.connect(playCtx.destination)
  const startAt = Math.max(playCtx.currentTime, nextPlayTime)
  src.start(startAt)
  nextPlayTime = startAt + buf.duration
  activeSources.push(src)
  src.onended = () => {
    activeSources = activeSources.filter((x) => x !== src)
    if (ws && ws.readyState === WebSocket.OPEN && meta?.run_id) {
      ws.send(JSON.stringify({
        action: 'playback.chunk.completed',
        run_id: meta.run_id,
        turn_id: meta.turn_id,
        chunk_id: meta.chunk_id,
      }))
    }
  }
}

function downsampleTo16k(float32, inRate) {
  const ratio = inRate / 16000
  const outLen = Math.floor(float32.length / ratio)
  const out = new Int16Array(outLen)
  for (let i = 0; i < outLen; i++) {
    const s = Math.max(-1, Math.min(1, float32[Math.floor(i * ratio)]))
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff
  }
  return out.buffer
}

async function startMic() {
  mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
  captureCtx = new (window.AudioContext || window.webkitAudioContext)()
  const source = captureCtx.createMediaStreamSource(mediaStream)
  processor = captureCtx.createScriptProcessor(4096, 1, 1)
  processor.onaudioprocess = (e) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return
    const pcm16 = downsampleTo16k(e.inputBuffer.getChannelData(0), captureCtx.sampleRate)
    ws.send(pcm16)
  }
  source.connect(processor)
  processor.connect(captureCtx.destination)
}

async function quickTestTool(name) {
  toolRunning.value = name
  try {
    const defaultArgs =
      name === 'run_offshore_fire_check'
        ? { video_key: 'pos_factory_fire', model_code: 'F4', fog_beta: 0.8, clahe_mode: 'auto' }
        : name === 'record_offshore_alarm_feedback'
          ? { verdict: 'confirm_fire', model_code: 'F4', video_name: '前端直测验证', cusum_h: 5.5 }
          : {}
    const res = await mossLiveApi.toolTest({ name, arguments: defaultArgs })
    const d = res?.data || res
    upsertMsg('tool', `[本地直测] ${d.tool}（耗时 ${d.elapsedMs}ms）：${JSON.stringify(d.result).slice(0, 320)}`, `local-${Date.now()}`)
    activeTab.value = 'chat'
    ElMessage.success(`工具 ${name} 执行成功（${d.elapsedMs}ms）`)
  } catch (e) {
    ElMessage.error(e?.message || `工具 ${name} 执行失败`)
  } finally {
    toolRunning.value = ''
  }
}

async function startCall() {
  connecting.value = true
  connectStage.value = '正在连接本地 WS 代理...'
  clearTimeout(connectTimer)
  connectTimer = setTimeout(() => {
    if (connecting.value && !connected.value) {
      ElMessage.error('连接超时（15s）：请确认已重启 Vite 开发服务器以生效 ws: true 代理，且后端 5001 端口正在运行')
      stopCall()
    }
  }, 15000)

  try {
    const url = mossLiveApi.wsUrl({
      model: form.model,
      voiceId: form.voiceId,
      enableTools: form.enableTools ? '1' : '0',
      personaPrompt: form.personaPrompt,
    })
    ws = new WebSocket(url)
    ws.binaryType = 'arraybuffer'
    ws.onopen = () => {
      connectStage.value = '代理已连上，正在握手 MOSS-Live...'
      ws.send(JSON.stringify({ action: 'attach_session', session_id: null }))
    }
    ws.onmessage = async (evt) => {
      if (evt.data instanceof ArrayBuffer) {
        playPcm48k(evt.data, lastAudioCtx)
        return
      }
      const msg = JSON.parse(evt.data)
      const act = msg.action
      const d = msg.data || {}
      if (act === 'session_attached') {
        clearTimeout(connectTimer)
        sessionId.value = d.session_id || ''
        connected.value = true
        connecting.value = false
        connectStage.value = '已接通'
        callSeconds.value = 0
        clearInterval(callTimer)
        callTimer = setInterval(() => { callSeconds.value += 1 }, 1000)
        ws.send(JSON.stringify({ action: 'mic_state', enabled: true }))
        try {
          await startMic()
          ElMessage.success('MOSS-Live 全双工通话已接通，可以直接说话！')
        } catch (micErr) {
          ElMessage.warning(`会话已接通，但麦克风初始化失败（${micErr?.message || '无权限或无设备'}），请检查浏览器麦克风权限`)
        }
      } else if (act === 'input.transcript.updated' || act === 'input.transcript.done') {
        upsertMsg('user', d.text || '', `in-${d.turn_id || d.item_id || 'cur'}`)
      } else if (act === 'output.transcript.updated' || act === 'output.transcript.done') {
        upsertMsg('assistant', d.text || '', `out-${d.run_id || d.turn_id || 'cur'}`)
      } else if (act === 'response.audio.context') {
        lastAudioCtx = d
      } else if (act === 'response.audio.stop' || act === 'response.interrupted') {
        flushPlayback()
        if (ws?.readyState === WebSocket.OPEN && d.run_id) {
          ws.send(JSON.stringify({ action: 'playback.stopped', run_id: d.run_id, turn_id: d.turn_id, played_audio_ms: 0 }))
        }
        if (act === 'response.interrupted') {
          upsertMsg('assistant', '[本轮已被用户语义打断]', `out-${d.run_id || d.turn_id || 'cur'}`, { interrupted: true })
        }
      } else if (act === 'response.audio.done' && d.run_id) {
        ws.send(JSON.stringify({ action: 'playback.completed', run_id: d.run_id, turn_id: d.turn_id }))
      } else if (act === 'proxy.tool.started') {
        upsertMsg('tool', `正在执行 ${d.name}(${d.arguments || '{}'}) ...`, `tool-${d.call_id}`)
      } else if (act === 'proxy.tool.completed') {
        upsertMsg('tool', `完成 ${d.tool}（耗时 ${d.elapsedMs}ms）：${JSON.stringify(d.result).slice(0, 240)}`, `tool-${d.call_id}`)
      } else if (act === 'proxy.error' || act === 'error') {
        clearTimeout(connectTimer)
        connecting.value = false
        ElMessage.error(d.message || 'MOSS-Live 会话错误')
      }
    }
    ws.onclose = () => {
      clearTimeout(connectTimer)
      stopCall(true)
    }
    ws.onerror = () => {
      clearTimeout(connectTimer)
      connecting.value = false
      ElMessage.error('WebSocket 连接失败：请确认已重启前端 Vite（已补齐 ws: true）及后端 Flask（5001 端口）')
    }
  } catch (e) {
    clearTimeout(connectTimer)
    connecting.value = false
    ElMessage.error(e?.message || '启动通话失败')
  }
}

function onVoiceChange(vid) {
  if (connected.value && ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: 'change_voice', voice_name: vid }))
    ElMessage.success('已发送音色热切换指令，将在下一轮回答生效')
  }
}

function stopCall(fromClose = false) {
  clearTimeout(connectTimer)
  clearInterval(callTimer)
  connected.value = false
  connecting.value = false
  flushPlayback()
  if (processor) { try { processor.disconnect() } catch {} processor = null }
  if (captureCtx) { try { captureCtx.close() } catch {} captureCtx = null }
  if (mediaStream) { mediaStream.getTracks().forEach((t) => t.stop()); mediaStream = null }
  if (!fromClose && ws) { try { ws.close() } catch {} }
  ws = null
}

onMounted(loadConfig)
onBeforeUnmount(() => stopCall())
</script>

<style scoped>
.moss-page { padding: 14px; display: flex; flex-direction: column; gap: 14px; }
.moss-banner { background: linear-gradient(135deg, #111827 0%, #1e293b 55%, #0f766e 100%); color: #fff; border: none; }
.banner-row { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
.banner-title { margin: 0 0 6px; font-size: 18px; font-weight: 700; color: #f8fafc; }
.banner-sub { margin: 0; font-size: 12.5px; color: #cbd5e1; max-width: 780px; line-height: 1.5; }
.banner-sub code { background: rgba(255,255,255,0.12); padding: 1px 5px; border-radius: 3px; color: #a7f3d0; }
.status-pills { display: flex; gap: 8px; flex-wrap: wrap; }
.card-hd { display: flex; justify-content: space-between; align-items: center; font-weight: 600; }
.btn-row { display: flex; gap: 8px; }
.tool-item { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; }
.tool-hd { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
.tool-desc { font-size: 11.5px; color: #475569; line-height: 1.45; }
.chat-box { min-height: 280px; max-height: 400px; overflow-y: auto; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; }
.msg-item { margin-bottom: 10px; padding: 8px 10px; border-radius: 6px; background: #fff; border: 1px solid #e2e8f0; }
.msg-item.user { border-left: 3px solid #2563eb; }
.msg-item.assistant { border-left: 3px solid #059669; }
.msg-item.tool { border-left: 3px solid #d97706; background: #fffbeb; }
.msg-meta { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.msg-time { font-size: 11px; color: #94a3b8; }
.msg-text { font-size: 13px; color: #0f172a; line-height: 1.55; white-space: pre-wrap; }
.diag-box { margin-top: 14px; }
.diag-title { display: flex; justify-content: space-between; align-items: center; font-size: 13px; font-weight: 600; margin-bottom: 8px; }
</style>
