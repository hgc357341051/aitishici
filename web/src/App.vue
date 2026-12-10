<script setup lang="ts">
import { computed } from 'vue'
import {
  AlertCircle, CheckCircle2, CircleHelp, Heart, History, Info, Layers,
  Plus, Server, Wand2, X,
} from 'lucide-vue-next'
import { useAppStore, type ViewKey } from './stores/app'
import HomeView from './views/HomeView.vue'
import ScenesView from './views/ScenesView.vue'
import HistoryView from './views/HistoryView.vue'
import ModelListView from './views/ModelListView.vue'
import AboutView from './views/AboutView.vue'
import ModelForm from './components/ModelForm.vue'

const store = useAppStore()

// 一级入口固定 5 项（DESIGN §18.1）：移除「六要素设置」与整个「即将开放」分组。
// 原 nav-foot 的版本信息移到「关于 / 帮助」页展示，侧栏底部只留一个动作。
const navItems = [
  { key: 'home' as ViewKey, label: '增强工作台', icon: Wand2 },
  { key: 'scenes' as ViewKey, label: '场景与模板', icon: Layers },
  { key: 'history' as ViewKey, label: '历史记录', icon: History },
  { key: 'models' as ViewKey, label: '模型管理', icon: Server },
  { key: 'about' as ViewKey, label: '关于 / 帮助', icon: CircleHelp },
]
const currentLabel = computed(() => navItems.find((i) => i.key === store.activeView)?.label ?? '')

function toastIcon(kind: 'success' | 'error' | 'info') {
  return kind === 'success' ? CheckCircle2 : kind === 'error' ? AlertCircle : Info
}

function onSaved() {
  store.closeModelForm()
  store.loadModels(true)
  store.showToast('success', '模型已保存')
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark"><Wand2 :size="20" aria-hidden="true" /></span>
        <span>ai提示词增强器</span>
      </div>

      <nav class="nav" aria-label="主导航">
        <button
          v-for="item in navItems"
          :key="item.key"
          class="nav-item"
          :class="{ active: store.activeView === item.key }"
          :aria-current="store.activeView === item.key ? 'page' : undefined"
          @click="store.navigate(item.key)"
        >
          <component :is="item.icon" :size="20" aria-hidden="true" />
          <span>{{ item.label }}</span>
        </button>
      </nav>

      <!-- 页脚快捷动作：不是导航项，自身不带 aria-current（DESIGN §21）。 -->
      <button
        type="button"
        class="nav-foot-btn"
        aria-label="前往关于与帮助，查看赞赏码"
        @click="store.navigate('about')"
      >
        <Heart :size="16" aria-hidden="true" />
        <span>打赏一下吧</span>
      </button>
    </aside>

    <div class="main-area">
      <header class="topbar">
        <div class="crumb">
          <span>工作台</span><span aria-hidden="true">/</span><strong>{{ currentLabel }}</strong>
        </div>
        <button class="btn btn-primary" @click="store.openModelForm()">
          <Plus :size="20" aria-hidden="true" />添加模型
        </button>
      </header>

      <main class="main-scroll">
        <div class="view-wrap">
          <HomeView v-if="store.activeView === 'home'" />
          <ScenesView v-else-if="store.activeView === 'scenes'" />
          <HistoryView v-else-if="store.activeView === 'history'" />
          <ModelListView v-else-if="store.activeView === 'models'" />
          <AboutView v-else-if="store.activeView === 'about'" />
        </div>
      </main>
    </div>

    <ModelForm
      v-if="store.modelFormOpen"
      :model="store.editingModel"
      @close="store.closeModelForm()"
      @saved="onSaved"
    />

    <div class="toast-host" aria-live="polite" aria-atomic="false">
      <div v-for="t in store.toasts" :key="t.id" class="toast" :class="`toast-${t.kind}`">
        <component :is="toastIcon(t.kind)" :size="16" aria-hidden="true" />
        <span>{{ t.text }}</span>
        <button v-if="t.actionLabel" class="btn btn-sm" @click="store.runToastAction(t)">{{ t.actionLabel }}</button>
        <button class="icon-btn" aria-label="关闭提示" @click="store.dismissToast(t.id)">
          <X :size="16" aria-hidden="true" />
        </button>
      </div>
    </div>
  </div>
</template>
