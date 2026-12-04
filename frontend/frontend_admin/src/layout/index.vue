<template>
  <el-container class="layout">
    <el-aside
      :width="collapse ? `${ASIDE_COLLAPSED}px` : `${asideWidth}px`"
      class="aside"
      :class="{ 'aside-resizing': resizing }"
    >
      <div class="logo" :class="{ 'logo-collapsed': collapse }">
        <img v-if="collapse" class="logo-icon" src="/brand-icon.svg" alt="Tiger AI" />
        <img v-else class="logo-lockup" src="/brand-logo.svg" alt="Tiger AI" />
      </div>
      <el-menu
        :default-active="$route.path"
        :collapse="collapse"
        :show-timeout="0"
        :hide-timeout="0"
        router
        background-color="transparent"
        text-color="#bcd0f5"
        active-text-color="#fff"
        class="side-menu"
      >
        <el-menu-item index="/index">
          <el-icon><HomeFilled /></el-icon>
          <template #title>首页</template>
        </el-menu-item>

        <!-- AI智能识别 / 系统管理 等均由后端菜单(sys_menu)驱动，受权限控制 -->
        <MenuItem v-for="m in store.routers" :key="m.id" :item="m" base-path="" />

        <!-- 种子菜单存在本地改动时，用权限受控的只读入口保证新场景总览可发现。 -->
        <el-menu-item
          v-if="showScenarioFallback"
          index="/ai/scenarios"
          title="生产模型场景"
        >
          <el-icon><Grid /></el-icon>
          <template #title>生产模型场景</template>
        </el-menu-item>
      </el-menu>

      <!-- 拖拽调整侧边栏宽度：双击恢复默认；键盘左右方向键微调 -->
      <div
        v-show="!collapse"
        class="aside-resizer"
        :class="{ active: resizing }"
        role="separator"
        aria-orientation="vertical"
        aria-label="调整侧边栏宽度"
        :aria-valuemin="ASIDE_MIN"
        :aria-valuemax="ASIDE_MAX"
        :aria-valuenow="asideWidth"
        tabindex="0"
        title="拖动调整宽度，双击恢复默认"
        @pointerdown="onResizeStart"
        @dblclick="resetAsideWidth"
        @keydown="onResizerKeydown"
      ></div>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="header-left">
          <el-icon class="collapse-btn" @click="collapse = !collapse"><Fold /></el-icon>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/index' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="$route.meta.title">{{ $route.meta.title }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-tag v-if="store.isAdmin" type="danger">超级管理员 · 全组织全权限</el-tag>
          <el-select
            v-if="store.contexts.length"
            :model-value="store.contextOrgId"
            :placeholder="store.isAdmin ? '全部组织（切换不限制超管权限）' : '请选择工作身份'"
            style="width: 240px"
            :loading="switchingContext"
            @change="switchWorkContext"
          >
            <el-option v-for="c in store.contexts" :key="c.orgId" :value="c.orgId"
              :label="`${c.orgTypeName || c.orgType} / ${c.orgName}`" />
          </el-select>
          <a
            class="portal-link"
            :href="portalUrl"
            target="_blank"
            rel="noopener noreferrer"
            title="打开项目门户"
          >
            <el-icon><House /></el-icon>
            <span>项目门户</span>
          </a>
          <el-dropdown @command="onCommand">
            <span class="user">
              <el-avatar :size="30" class="avatar">{{ store.nickname.charAt(0) }}</el-avatar>
              <span class="uname">{{ store.nickname }}</span>
              <el-tag v-if="store.isAdmin" size="small" type="danger" effect="dark">超管</el-tag>
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="home">首页</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="main">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" :key="`${$route.path}:${store.contextRevision}`" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'

import { useUserStore } from '../store/user'
import { logout as logoutApi } from '../api/auth'
import { resolvePortalUrl } from '../utils/portal'
import MenuItem from './MenuItem.vue'

const router = useRouter()
const store = useUserStore()
const collapse = ref(false)

// ---------------- 侧边栏宽度可拖拽调整（记忆到本地）
const ASIDE_DEFAULT = 220
const ASIDE_MIN = 180
const ASIDE_MAX = 420
const ASIDE_COLLAPSED = 64
const ASIDE_WIDTH_KEY = 'layout-aside-width'

/** 最大宽度不超过视口的 45%，避免窄屏下把内容区挤没 */
const maxAsideWidth = () => Math.max(ASIDE_MIN, Math.min(ASIDE_MAX, Math.floor(window.innerWidth * 0.45)))
const clampAside = (w) => Math.round(Math.max(ASIDE_MIN, Math.min(maxAsideWidth(), Number(w) || ASIDE_DEFAULT)))

const readSavedWidth = () => {
  try {
    const n = Number(localStorage.getItem(ASIDE_WIDTH_KEY))
    return n > 0 ? clampAside(n) : ASIDE_DEFAULT
  } catch {
    return ASIDE_DEFAULT
  }
}
const saveWidth = (w) => {
  try { localStorage.setItem(ASIDE_WIDTH_KEY, String(w)) } catch { /* 本地存储不可用时忽略 */ }
}

const asideWidth = ref(readSavedWidth())
const resizing = ref(false)
let dragStartX = 0
let dragStartWidth = 0

const onResizeMove = (e) => {
  asideWidth.value = clampAside(dragStartWidth + (e.clientX - dragStartX))
}
const stopResize = () => {
  if (!resizing.value) return
  resizing.value = false
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', stopResize)
  window.removeEventListener('pointercancel', stopResize)
  document.body.classList.remove('aside-resizing-global')
  saveWidth(asideWidth.value)
}
const onResizeStart = (e) => {
  if (e.button != null && e.button !== 0) return
  e.preventDefault()
  dragStartX = e.clientX
  dragStartWidth = asideWidth.value
  resizing.value = true
  // 拖拽期间禁用文本选中与 iframe/视频抢事件，并固定 ew-resize 光标
  document.body.classList.add('aside-resizing-global')
  window.addEventListener('pointermove', onResizeMove)
  window.addEventListener('pointerup', stopResize)
  window.addEventListener('pointercancel', stopResize)
}
const resetAsideWidth = () => {
  asideWidth.value = ASIDE_DEFAULT
  saveWidth(ASIDE_DEFAULT)
}
const onResizerKeydown = (e) => {
  const step = e.shiftKey ? 40 : 10
  if (e.key === 'ArrowLeft') {
    asideWidth.value = clampAside(asideWidth.value - step)
  } else if (e.key === 'ArrowRight') {
    asideWidth.value = clampAside(asideWidth.value + step)
  } else if (e.key === 'Home') {
    asideWidth.value = ASIDE_MIN
  } else if (e.key === 'End') {
    asideWidth.value = maxAsideWidth()
  } else if (e.key === 'Enter') {
    resetAsideWidth()
    return
  } else {
    return
  }
  e.preventDefault()
  saveWidth(asideWidth.value)
}
const onWindowResize = () => {
  const next = clampAside(asideWidth.value)
  if (next !== asideWidth.value) asideWidth.value = next
}
onMounted(() => window.addEventListener('resize', onWindowResize))
onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  stopResize()
})
const switchingContext = ref(false)
const switchWorkContext = async (orgId) => {
  switchingContext.value = true
  try {
    await store.switchContext(orgId)
    await router.push('/index')
  } finally {
    switchingContext.value = false
  }
}
const portalUrl = computed(() => resolvePortalUrl())

const menuContainsPath = (items, wantedPath, basePath = '') => (items || []).some((item) => {
  const path = item.path || ''
  const fullPath = path.startsWith('/') ? path : `${basePath}/${path}`.replace(/\/+/g, '/')
  return fullPath === wantedPath || menuContainsPath(item.children, wantedPath, fullPath)
})

const showScenarioFallback = computed(() => (
  store.hasPerm('ai:model:list') && !menuContainsPath(store.routers, '/ai/scenarios')
))

const onCommand = async (cmd) => {
  if (cmd === 'home') {
    router.push('/index')
  } else if (cmd === 'logout') {
    await ElMessageBox.confirm('确定退出登录？', '提示', { type: 'warning' })
    try { await logoutApi() } catch (e) { /* ignore */ }
    store.logout()
    router.push('/login')
  }
}
</script>

<style>
/* 拖拽侧边栏期间：全局固定光标、禁止选中文本、避免 iframe/视频吞掉 pointer 事件 */
body.aside-resizing-global {
  cursor: ew-resize !important;
  user-select: none !important;
}
body.aside-resizing-global iframe,
body.aside-resizing-global video,
body.aside-resizing-global canvas {
  pointer-events: none !important;
}
</style>

<style scoped>
.layout {
  height: 100vh;
}
.aside {
  position: relative;
  background: linear-gradient(180deg, #0c1733 0%, #0a1126 100%);
  border-right: 1px solid rgba(120, 170, 255, 0.12);
  overflow: hidden;
  transition: width 0.28s ease;
  height: 100vh;
  display: flex;
  flex-direction: column;
}
/* 拖拽中关闭宽度过渡，跟手无延迟 */
.aside.aside-resizing {
  transition: none;
}
.aside-resizer {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: 6px;
  cursor: ew-resize;
  z-index: 10;
  touch-action: none;
  background: transparent;
  transition: background 0.15s;
}
.aside-resizer::after {
  content: '';
  position: absolute;
  top: 50%;
  right: 1px;
  width: 3px;
  height: 36px;
  margin-top: -18px;
  border-radius: 2px;
  background: rgba(120, 170, 255, 0);
  transition: background 0.15s;
}
.aside-resizer:hover,
.aside-resizer:focus-visible,
.aside-resizer.active {
  background: rgba(64, 158, 255, 0.35);
  outline: none;
}
.aside-resizer:hover::after,
.aside-resizer:focus-visible::after,
.aside-resizer.active::after {
  background: rgba(190, 215, 255, 0.85);
}
.logo {
  height: 60px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 18px;
  border-bottom: 1px solid rgba(120, 170, 255, 0.12);
}
.logo-icon {
  width: 34px;
  height: 34px;
  display: block;
}
.logo-lockup {
  width: 175px;
  max-width: 100%;
  height: auto;
  display: block;
}
.logo-collapsed {
  padding: 0 15px;
}
.side-menu {
  border-right: none;
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
}
/* 菜单滚动条：暗色细滚动条，不占布局 */
.side-menu::-webkit-scrollbar {
  width: 6px;
}
.side-menu::-webkit-scrollbar-thumb {
  background: rgba(120, 170, 255, 0.25);
  border-radius: 3px;
}
.side-menu::-webkit-scrollbar-thumb:hover {
  background: rgba(120, 170, 255, 0.45);
}
.side-menu::-webkit-scrollbar-track {
  background: transparent;
}
.side-menu :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(64, 158, 255, 0.25), transparent);
  border-right: 3px solid #409eff;
}
/* 子菜单内联展开/收起：实际走 el-collapse-transition(max-height 动画)，
   默认 var(--el-transition-duration)=0.3s 偏慢，缩短至 0.1s 近乎瞬开 */
.side-menu :deep(.el-collapse-transition-enter-active),
.side-menu :deep(.el-collapse-transition-leave-active) {
  transition-duration: 0.1s !important;
}
/* 菜单项 hover/激活的过渡也压短，点击反馈更即时 */
.side-menu :deep(.el-menu-item),
.side-menu :deep(.el-sub-menu__title) {
  transition: background-color 0.12s, color 0.12s;
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 1px solid #eef1f6;
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.03);
}
.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.portal-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid #dce6f5;
  background: #f5f8fd;
  color: #1f4e8c;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
}
.portal-link:hover {
  background: #eaf2ff;
  border-color: #9ec5ff;
  color: #0d47a1;
}
.collapse-btn {
  font-size: 18px;
  cursor: pointer;
  color: #5a6b87;
}
.user {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  color: #3a4a63;
}
.avatar {
  background: linear-gradient(135deg, #409eff, #6a5acd);
  color: #fff;
}
.main {
  background: #f4f6fb;
  padding: 16px;
}
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
