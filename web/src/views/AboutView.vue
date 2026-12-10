<script setup lang="ts">
import { ref } from 'vue'

// 版本由 vite.config.ts 在构建时读取 package/manifest 的 version 注入，页面不写死。
// 发布方把 manifest 升位后重新构建即同步（SPEC §15.4 / Q5）。
const version = __APP_VERSION__
const imgFailed = ref(false)
// 与 vite base 一致；public 资源构建后位于该网关前缀根下（SPEC §15.4 图片引用路径）。
const rewardSrc = '/app/prompt-enhancer/reward-code.png'
</script>

<template>
  <section class="about" aria-label="关于与帮助">
    <h1 class="about-title">关于与帮助</h1>
    <p class="about-lead">把一句模糊需求，按六要素补全成清晰、可执行、易理解的提示词。规则写在「场景与模板」里，模型接在「模型管理」里，每次增强的结果留在「历史记录」里。</p>

    <dl class="meta-list">
      <div><dt>应用</dt><dd>ai提示词增强器 · 飞牛 fnOS</dd></div>
      <div><dt>版本</dt><dd class="num">{{ version }}</dd></div>
      <div><dt>作者</dt><dd>hgc357341051</dd></div>
      <div><dt>发布者</dt><dd>hgc357341051</dd></div>
    </dl>

    <h2 class="about-h2">赞赏码</h2>
    <p>这个工具由 hgc357341051 维护。如果它帮你省下了时间，可以扫码请作者喝杯咖啡。<strong>不打赏不影响任何功能</strong>。</p>

    <div class="reward-frame">
      <img
        v-if="!imgFailed"
        :src="rewardSrc"
        alt="赞赏码，扫码可向作者打赏"
        width="520"
        height="520"
        loading="lazy"
        @error="imgFailed = true"
      />
      <p v-else class="field-hint">赞赏码图片未能加载，刷新页面或稍后重试即可。</p>
    </div>
    <p class="field-hint">图片按原样展示，不加反色或滤镜，明暗主题下都能扫码。</p>

    <h2 class="about-h2">怎么用</h2>
    <ol class="steps">
      <li>在「模型管理」添加一个 OpenAI 兼容或 Anthropic 原生模型，先点「测试连接」。</li>
      <li>在「增强工作台」写一句模糊需求，选场景与任务类型，点「开始增强」。</li>
      <li>结果按六要素分段展示，可整段复制；每次增强都会存进「历史记录」。</li>
      <li>想改增强器的写法，去「场景与模板」编辑对应组合的工作规则。</li>
    </ol>
  </section>
</template>

<style scoped>
.about { display: flex; flex-direction: column; gap: var(--space-lg); max-width: 68ch; }
.about-title { font-size: var(--fs-lead); font-weight: var(--fw-medium); line-height: var(--lh-title); }
.about-h2 { margin-top: var(--space-lg); font-size: var(--fs-body); font-weight: var(--fw-medium); line-height: var(--lh-title); }
.about-lead, .about p { font-size: var(--fs-body); line-height: var(--lh-body); }
.meta-list { margin: 0; display: flex; flex-direction: column; gap: var(--space-sm); }
.meta-list > div { display: flex; align-items: baseline; gap: var(--space-md); }
.meta-list dt { flex: 0 0 var(--space-block); font-size: var(--fs-small); color: var(--muted); }
.meta-list dd { margin: 0; font-size: var(--fs-body); color: var(--ink); }
/* 有框的平面容器：light 融白、dark 成深色框；无滤镜、无遮罩、无阴影（DESIGN §20.3）。 */
.reward-frame {
  width: fit-content; padding: var(--space-md);
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--rounded-md);
}
.reward-frame img {
  display: block; width: 100%; max-width: 260px; height: auto;
  aspect-ratio: 1 / 1; object-fit: contain; border-radius: var(--rounded-sm);
}
.steps { margin: 0; padding-left: var(--space-xl); display: flex; flex-direction: column; gap: var(--space-sm); font-size: var(--fs-body); line-height: var(--lh-body); }
</style>
