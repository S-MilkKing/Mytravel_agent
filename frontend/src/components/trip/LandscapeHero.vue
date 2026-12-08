<template>
  <header class="hero" ref="hero">
    <div aria-hidden="true" class="scenery">
      <div class="sun"></div><div class="ridge far"></div><div class="ridge near"></div>
    </div>
    <div class="hero-copy">
      <h1>规划你的下一程</h1>
      <p>选好目的地与日期，按你的偏好安排每日行程。</p>
    </div>
  </header>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

const hero = ref<HTMLElement | null>(null)
let frame = 0
let motion: MediaQueryList | undefined

function update() {
  frame = 0
  const offset = motion?.matches ? 0 : Math.min(window.scrollY, 440)
  hero.value?.style.setProperty('--drift', offset * 0.15 + 'px')
}
function schedule() {
  if (!frame) frame = requestAnimationFrame(update)
}
onMounted(() => {
  motion = matchMedia('(prefers-reduced-motion: reduce)')
  motion.addEventListener('change', schedule)
  window.addEventListener('scroll', schedule, { passive: true })
  update()
})
onUnmounted(() => {
  window.removeEventListener('scroll', schedule)
  motion?.removeEventListener('change', schedule)
  cancelAnimationFrame(frame)
})
</script>

<style scoped>
.hero { position: relative; isolation: isolate; overflow: hidden; background: #a4d3c7; border-radius: 20px; min-height: 300px; display: flex; align-items: center; }
.scenery { position: absolute; inset: 0; z-index: -1; overflow: hidden; background: linear-gradient(120deg,#deede2 16%,#b5ddce 60%,#94c6bd); }
.sun { position: absolute; top: 13%; right: 16%; width: clamp(60px,8vw,106px); aspect-ratio: 1; border-radius: 50%; background: #fff0bf; transform: translateY(var(--drift,0px)); }
.ridge { position: absolute; inset: 0 -6% -75px; transform: translateY(var(--drift,0px)); }
.far { background: linear-gradient(150deg,#a2cec0,#659e94); clip-path: polygon(0 95%,34% 85%,46% 60%,52% 66%,65% 33%,69% 39%,77% 17%,80% 24%,83% 22%,100% 56%,100% 100%,0 100%); }
.near { background: linear-gradient(115deg,#7caba0 12%,#245d58 86%); clip-path: polygon(0 97%,34% 89%,46% 79%,52% 80%,60% 65%,64% 68%,71% 52%,77% 58%,89% 29%,93% 32%,100% 18%,100% 100%,0 100%); transform: translateY(calc(var(--drift,0px) * .4)); }
.hero-copy { padding: 40px clamp(24px,5vw,72px); color: #133b36; }
h1 { margin: 0 0 14px; font: 700 clamp(36px,5vw,70px)/1.16 'STZhongsong','Songti SC','SimSun',serif; letter-spacing: .035em; }
p { margin: 0; font-size: 15px; line-height: 1.8; }
@media (prefers-reduced-motion: no-preference) {
  .hero-copy { animation: arrive .75s ease-out both; }
  .scenery { animation: panorama 1.1s ease-out both; }
  @keyframes arrive { from { opacity: 0; transform: translateY(14px); } }
  @keyframes panorama { from { transform: scale(1.06); } }
}
@media (max-width: 640px) {
  .hero { min-height: 250px; align-items: flex-start; }
  .hero-copy { padding: 32px 20px; max-width: 80%; }
  .sun { top: 43%; right: 9%; }
  p { font-size: 13px; }
}
</style>

