<template>
  <el-drawer
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    size="430px"
    :with-header="false"
    class="moss-dock-drawer"
  >
    <div class="dock-wrap">
      <!-- 顶部指挥舱头 -->
      <div class="dock-head">
        <div class="dock-title-row">
          <div class="dock-badge">
            <span class="dot" :class="connected ? 'live' : connecting ? 'busy' : 'idle'" />
            <span>MOSS-Live 全双工语音指挥官</span>
          </div>
          <el-button link size="small" style="color: #94a3b8" @click="emit('update:modelValue', false)">收起</el-button>
        </div>
        <div class="dock-sub">
          <span>{{ connected ? `通话中 · ${formatDur(callSeconds)}` : connecting ? connectStage : '按需建连 · 语音直驱海上烟火监测与图表联动' }}</span>
          <el-tag size="small" :type="cfg.configured ? 'success' : 'danger'" effect="dark">
            {{ cfg.configured ? cfg.apiKeyMasked : '未配Key' }}
          </el-tag>
        </div>

        <!-- 动态声波条 -->
        <div v-if="connected" class="wave-bar">
          <span v-for="i in 14" :key="i" class="bar" :style="{ animationDelay: `${i * 0.08}s` }" />
          <span class="wave-tip">全双工监听中 · 随时可插话打断</span>
        </div>
      </div>

      <!-- 快捷配置条 -->
      <div class="dock-controls">
        <el-row :gutter="8">
          <el-col :span="12">
            <div class="ctrl-lbl">模型版本</div>
            <el-select v-model="form.model" size="small" :disabled="connected" filterable allow-create style="width: 100%">
              <el-option label="moss-live-1.0（稳定版）" value="moss-live-1.0" />
              <el-option label="moss-live-1.1（新版限免）" value="moss-live-1.1" />
            </el-select>
          </el-col>
          <el-col :span="12">
            <div class="ctrl-lbl">音色（通话中可热切）</div>
            <el-select v-model="form.voiceId" size="small" style="width: 100%" @change="onVoiceChange">
              <el-option v-for="v in cfg.voices" :key="v.id" :label="v.name" :value="v.id" />
            </el-select>
          </el-col>
        </el-row>

        <div class="dock-btns">
          <el-button
            v-if="!connected"
            type="primary"
            :loading="connecting"
            @click="startCall"
            style="flex: 1"
          >
            {{ connecting ? connectStage : '一键开始全双工语音指挥' }}
          </el-button>
          <el-button v-else type="danger" @click="stopCall()" style="flex: 1">
            挂断并结算（{{ formatDur(callSeconds) }}）
          </el-button>
          <el-button size="default" :loading="testing" @click="runDiagnostic">体检</el-button>
        </div>
      </div>

      <!-- 语音口令示范卡 -->
      <div class="prompt-hints">
        <div class="hint-title">推荐语音口令（对着麦克风直接说，自动联动左侧大屏）：</div>
        <div class="hint-chips">
          <span class="chip" @click="copyHint('小虎，查一下海上平台部署了哪些烟火检测模型，哪个最准？')">
            ① 查6模型精度对比
          </span>
          <span class="chip" @click="copyHint('帮我用 F4 模型在浓海雾下跑一下工厂火灾视频检测，看看有没有火险')">
            ② 语音跑F4浓海雾检测并刷图表
          </span>
          <span class="chip" @click="copyHint('等一下先别说了，直接告诉我一加一等于几')">
            ③ 播报中途插话测试语义打断
          </span>
          <span class="chip" @click="copyHint('把刚才那次告警标记为误报回灌，并给我新的阈值建议')">
            ④ 口头提交CCR误报回灌
          </span>
        </div>
      </div>

      <!-- 实时字幕与工具调用流 -->
      <div class="dock-feed">
        <div v-for="(m, idx) in messages" :key="idx" class="feed-item" :class="m.role">
          <div class="feed-meta">
            <el-tag size="small" :type="m.role === 'user' ? 'primary' : m.role === 'tool' ? 'warning' : 'success'">
              {{ m.role === 'user' ? '我' : m.role === 'tool' ? '平台联动' : 'MOSS-Live' }}
            </el-tag>
            <span class="feed-time">{{ m.time }}</span>
            <el-tag v-if="m.interrupted" size="small" type="danger">已打断</el-tag>
          </div>
          <div class="feed-text">{{ m.text }}</div>
        </div>
        <div v-if="!messages.length" class="feed-empty">
          点击上方「一键开始全双工语音指挥」，即可边看海上平台监控大屏、边口头下达烟火检测指令，结果将自动同步刷新主界面图表。
        </div>
      </div>

      <!-- 底部跳转 -->
      <div class="dock-foot">
        <span class="foot-note">1.1 限免至 12/20 · 结束请及时挂断</span>
        <el-button link type="primary" size="small" @click="goFullConsole">进入独立控制台 →</el-button>
      </div>
    </div>
  </el-drawer>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { mossLiveApi } from '../api/mossLive'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'status-change', 'tool-sync'])
const router = useRouter()

const testing = ref(false)
const connecting = ref(false)
const connected = ref(false)
const connectStage = ref('正在建连...')
const callSeconds = ref(0)
const messages = ref([])

const cfg = reactive({
  configured: false,
  apiKeyMasked: '',
  voices: [],
})

const form = reactive({
  model: 'moss-live-1.0',
  voiceId: '',
})

let ws = null
let mediaStream = null
let captureCtx = null
let processor = null
let playCtx = null
let nextPlayTime = 0
let activeSources = []
let lastAudioCtx = null
let connectTimer = null
let callTimer = null

function formatDur(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, '0')
  const s = String(sec % 60).padStart(2, '0')
  return `${m}:${s}`
}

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

function copyHint(txt) {
  navigator.clipboard?.writeText(txt).catch(() => {})
  ElMessage.info(`口令示范：「${txt}」`)
}

function goFullConsole() {
  emit('update:modelValue', false)
  router.push('/ai/moss-live')
}

async function loadConfig() {
  try {
    const res = await mossLiveApi.config()
    const d = res?.data || res
    cfg.configured = d.configured
    cfg.apiKeyMasked = d.apiKeyMasked
    cfg.voices = d.voices || []
    form.model = d.model || 'moss-live-1.0'
    form.voiceId = cfg.voices[0]?.id || ''
  } catch { /* ignore */ }
}

async function runDiagnostic() {
  testing.value = true
  try {
    const res = await mossLiveApi.testConnection({ model: form.model, voiceId: form.voiceId, enableTools: true, negotiateVideo: true })
    const d = res?.data || res
    ElMessage.success(`MOSS-Live 协议体检全部通过（${d.totalMs} ms）`)
    upsertMsg('tool', `协议体检通过（${d.totalMs}ms）：握手 / 4工具注册 / 音色 / VP8 全部 OK`, `diag-${Date.now()}`)
  } catch (e) {
    ElMessage.error(e?.message || '协议体检失败')
  } finally {
    testing.value = false
  }
}

function flushPlayback() {
  activeSources.forEach((s) => { try { s.stop() } catch {} })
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
    ws.send(downsampleTo16k(e.inputBuffer.getChannelData(0), captureCtx.sampleRate))
  }
  source.connect(processor)
  processor.connect(captureCtx.destination)
}

async function startCall() {
  connecting.value = true
  connectStage.value = '正在连接 WS 代理...'
  emit('status-change', { connected: false, connecting: true })
  clearTimeout(connectTimer)
  connectTimer = setTimeout(() => {
    if (connecting.value && !connected.value) {
      ElMessage.error('连接超时（15s），请确认前端 Vite 与后端 5001 端口均已启动')
      stopCall()
    }
  }, 15000)

  try {
    const url = mossLiveApi.wsUrl({ model: form.model, voiceId: form.voiceId, enableTools: '1' })
    ws = new WebSocket(url)
    ws.binaryType = 'arraybuffer'
    ws.onopen = () => {
      connectStage.value = '正在握手 MOSS-Live...'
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
        connected.value = true
        connecting.value = false
        callSeconds.value = 0
        clearInterval(callTimer)
        callTimer = setInterval(() => { callSeconds.value += 1 }, 1000)
        emit('status-change', { connected: true, connecting: false })
        ws.send(JSON.stringify({ action: 'mic_state', enabled: true }))
        try {
          await startMic()
          ElMessage.success('MOSS-Live 语音指挥官已接通，可以直接下达检测口令！')
        } catch (err) {
          ElMessage.warning(`会话已通，但麦克风权限失败：${err?.message || '请检查权限'}`)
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
          upsertMsg('assistant', '[本轮已被语音打断]', `out-${d.run_id || d.turn_id || 'cur'}`, { interrupted: true })
        }
      } else if (act === 'response.audio.done' && d.run_id) {
        ws.send(JSON.stringify({ action: 'playback.completed', run_id: d.run_id, turn_id: d.turn_id }))
      } else if (act === 'proxy.tool.started') {
        upsertMsg('tool', `正在后台执行 ${d.name}...`, `tool-${d.call_id}`)
      } else if (act === 'proxy.tool.completed') {
        upsertMsg('tool', `已完成 ${d.tool}（${d.elapsedMs}ms），已同步刷新主画面！`, `tool-${d.call_id}`)
        emit('tool-sync', d)
      } else if (act === 'proxy.error' || act === 'error') {
        clearTimeout(connectTimer)
        connecting.value = false
        ElMessage.error(d.message || 'MOSS-Live 错误')
      }
    }
    ws.onclose = () => stopCall(true)
    ws.onerror = () => {
      clearTimeout(connectTimer)
      connecting.value = false
      emit('status-change', { connected: false, connecting: false })
      ElMessage.error('WebSocket 连接失败')
    }
  } catch (e) {
    connecting.value = false
    emit('status-change', { connected: false, connecting: false })
    ElMessage.error(e?.message || '连接失败')
  }
}

function onVoiceChange(vid) {
  if (connected.value && ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: 'change_voice', voice_name: vid }))
    ElMessage.success('音色热切换已生效（下一轮播报生效）')
  }
}

function stopCall(fromClose = false) {
  clearTimeout(connectTimer)
  clearInterval(callTimer)
  connected.value = false
  connecting.value = false
  emit('status-change', { connected: false, connecting: false })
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
.dock-wrap { display: flex; flex-direction: column; height: 100%; background: #f8fafc; }
.dock-head { background: linear-gradient(135deg, #0f172a 0%, #134e4a 100%); color: #fff; padding: 16px; }
.dock-title-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.dock-badge { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 15px; }
.dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
.dot.idle { background: #94a3b8; }
.dot.busy { background: #f59e0b; animation: pulse 1s infinite; }
.dot.live { background: #10b981; box-shadow: 0 0 0 4px rgba(16, 185, 129, 0.28); animation: pulse 1.2s infinite; }
.dock-sub { display: flex; justify-content: space-between; align-items: center; font-size: 11.5px; color: #cbd5e1; }
.wave-bar { display: flex; align-items: center; gap: 3px; margin-top: 12px; padding: 6px 10px; background: rgba(255,255,255,0.08); border-radius: 6px; }
.wave-bar .bar { width: 3px; height: 14px; background: #34d399; border-radius: 2px; animation: wave 0.9s ease-in-out infinite; }
.wave-tip { margin-left: 8px; font-size: 11px; color: #a7f3d0; }
.dock-controls { padding: 12px 14px; background: #fff; border-bottom: 1px solid #e2e8f0; }
.ctrl-lbl { font-size: 11px; color: #64748b; margin-bottom: 4px; }
.dock-btns { display: flex; gap: 8px; margin-top: 10px; }
.prompt-hints { padding: 10px 14px; background: #f1f5f9; border-bottom: 1px solid #e2e8f0; }
.hint-title { font-size: 11px; color: #475569; margin-bottom: 6px; font-weight: 600; }
.hint-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 11px; background: #fff; border: 1px solid #cbd5e1; color: #1e293b; padding: 3px 8px; border-radius: 12px; cursor: pointer; transition: all 0.15s; }
.chip:hover { border-color: #0284c7; color: #0284c7; background: #f0f9ff; }
.dock-feed { flex: 1; overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
.feed-item { background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 10px; }
.feed-item.user { border-left: 3px solid #2563eb; }
.feed-item.assistant { border-left: 3px solid #059669; }
.feed-item.tool { border-left: 3px solid #d97706; background: #fffbeb; }
.feed-meta { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
.feed-time { font-size: 10.5px; color: #94a3b8; }
.feed-text { font-size: 12.5px; color: #0f172a; line-height: 1.5; }
.feed-empty { text-align: center; color: #64748b; font-size: 12px; padding: 32px 16px; line-height: 1.7; }
.dock-foot { padding: 10px 14px; background: #fff; border-top: 1px solid #e2e8f0; display: flex; justify-content: space-between; align-items: center; }
.foot-note { font-size: 11px; color: #64748b; }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.4; } }
@keyframes wave { 0%,100% { transform: scaleY(0.35); } 50% { transform: scaleY(1.15); } }
</style>
