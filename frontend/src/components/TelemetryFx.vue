<template>
  <div class="telemetry-fx" :class="`telemetry-fx--${kind}`" aria-hidden="true">
    <!-- 1. 左侧指标卡：全息安全护盾 + 扫描激光束 -->
    <svg
      v-if="kind === 'metric-shield'"
      class="telemetry-fx__svg telemetry-fx__svg--right"
      viewBox="0 0 120 72"
      preserveAspectRatio="xMaxYMid meet"
    >
      <defs>
        <linearGradient :id="`tfx-shield-beam-${uid}`" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="currentColor" stop-opacity="0" />
          <stop offset="50%" stop-color="currentColor" stop-opacity="0.72" />
          <stop offset="100%" stop-color="currentColor" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g transform="translate(80 36)">
        <circle class="tfx-orbit tfx-orbit--slow" r="28" fill="none" stroke="currentColor" stroke-width="0.9" stroke-dasharray="6 4 2 4" opacity="0.48" />
        <circle class="tfx-orbit tfx-orbit--rev" r="23" fill="none" stroke="currentColor" stroke-width="0.75" stroke-dasharray="14 8" opacity="0.34" />
        <path
          d="M0 -18 L14 -12 V1 C14 10 7.5 16.5 0 20 C-7.5 16.5 -14 10 -14 1 V-12 Z"
          fill="currentColor"
          fill-opacity="0.08"
          stroke="currentColor"
          stroke-width="1.25"
          opacity="0.72"
        />
        <rect x="-5" y="-8" width="10" height="16" rx="1.5" fill="none" stroke="currentColor" stroke-width="0.95" opacity="0.58" />
        <line x1="0" y1="-8" x2="0" y2="8" stroke="currentColor" stroke-width="0.7" opacity="0.45" />
        <g class="tfx-shield-scan">
          <rect x="-15" y="-3" width="30" height="6" :fill="`url(#tfx-shield-beam-${uid})`" />
          <line x1="-15" y1="0" x2="15" y2="0" stroke="currentColor" stroke-width="1.2" opacity="0.9" />
        </g>
      </g>
    </svg>

    <!-- 2. 左侧指标卡：声呐旋转雷达 + 回波脉冲 -->
    <svg
      v-else-if="kind === 'metric-radar'"
      class="telemetry-fx__svg telemetry-fx__svg--right"
      viewBox="0 0 120 72"
      preserveAspectRatio="xMaxYMid meet"
    >
      <defs>
        <linearGradient :id="`tfx-sonar-${uid}`" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="currentColor" stop-opacity="0.44" />
          <stop offset="100%" stop-color="currentColor" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g transform="translate(80 36)">
        <circle r="27" fill="none" stroke="currentColor" stroke-width="0.85" opacity="0.28" />
        <circle r="18" fill="none" stroke="currentColor" stroke-width="0.8" stroke-dasharray="3 3" opacity="0.34" />
        <circle r="9" fill="none" stroke="currentColor" stroke-width="0.8" opacity="0.4" />
        <line x1="-29" y1="0" x2="29" y2="0" stroke="currentColor" stroke-width="0.6" opacity="0.22" />
        <line x1="0" y1="-29" x2="0" y2="29" stroke="currentColor" stroke-width="0.6" opacity="0.22" />
        <circle class="tfx-ripple" r="27" fill="none" stroke="currentColor" stroke-width="1.2" />
        <g class="tfx-orbit tfx-orbit--radar">
          <path d="M0 0 L26 -6 A27 27 0 0 1 20 18 Z" :fill="`url(#tfx-sonar-${uid})`" />
          <line x1="0" y1="0" x2="26" y2="-6" stroke="currentColor" stroke-width="1.2" opacity="0.85" />
        </g>
        <circle class="tfx-blip tfx-blip--1" cx="12" cy="-9" r="2.1" fill="currentColor" />
        <circle class="tfx-blip tfx-blip--2" cx="-13" cy="11" r="1.8" fill="currentColor" />
        <circle r="2.2" fill="currentColor" opacity="0.92" />
      </g>
    </svg>

    <!-- 3. 左侧指标卡：实时流动心电告警脉冲波 -->
    <svg
      v-else-if="kind === 'metric-ecg'"
      class="telemetry-fx__svg"
      viewBox="0 0 240 72"
      preserveAspectRatio="none"
    >
      <line x1="0" y1="42" x2="240" y2="42" stroke="currentColor" stroke-width="0.65" opacity="0.18" />
      <polyline
        fill="none"
        stroke="currentColor"
        stroke-width="1"
        opacity="0.24"
        points="0,42 78,42 94,42 104,35 113,50 124,18 135,58 145,33 154,42 178,42 186,37 194,47 202,42 240,42"
      />
      <polyline
        class="tfx-ecg-flow"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        points="0,42 78,42 94,42 104,35 113,50 124,18 135,58 145,33 154,42 178,42 186,37 194,47 202,42 240,42"
      />
      <circle class="tfx-beacon" cx="124" cy="18" r="2.6" fill="currentColor" />
    </svg>

    <!-- 4. 底部卡 1：告警热度动态示波网格 + 流动波形 -->
    <svg
      v-else-if="kind === 'card-alarm'"
      class="telemetry-fx__svg"
      viewBox="0 0 320 120"
      preserveAspectRatio="none"
    >
      <g stroke="currentColor" stroke-width="0.5" opacity="0.14">
        <line x1="0" y1="30" x2="320" y2="30" />
        <line x1="0" y1="60" x2="320" y2="60" />
        <line x1="0" y1="90" x2="320" y2="90" />
        <line x1="80" y1="0" x2="80" y2="120" stroke-dasharray="3 4" />
        <line x1="160" y1="0" x2="160" y2="120" stroke-dasharray="3 4" />
        <line x1="240" y1="0" x2="240" y2="120" stroke-dasharray="3 4" />
      </g>
      <g class="tfx-wave-drift">
        <polyline
          fill="none"
          stroke="currentColor"
          stroke-width="0.9"
          opacity="0.22"
          points="0,78 96,78 122,78 138,70 150,86 164,50 176,92 188,68 198,78 228,78 238,72 248,84 258,78 320,78"
        />
        <polyline
          class="tfx-ecg-flow tfx-ecg-flow--wide"
          fill="none"
          stroke="currentColor"
          stroke-width="1.9"
          stroke-linecap="round"
          stroke-linejoin="round"
          points="0,78 96,78 122,78 138,70 150,86 164,50 176,92 188,68 198,78 228,78 238,72 248,84 258,78 320,78"
        />
      </g>
    </svg>

    <!-- 5. 底部卡 2：处置闭环双层全息雷达环 -->
    <svg
      v-else-if="kind === 'card-loop'"
      class="telemetry-fx__svg telemetry-fx__svg--right"
      viewBox="0 0 180 120"
      preserveAspectRatio="xMaxYMid meet"
    >
      <defs>
        <linearGradient :id="`tfx-loop-wedge-${uid}`" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="currentColor" stop-opacity="0.34" />
          <stop offset="100%" stop-color="currentColor" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g transform="translate(124 62)">
        <circle r="44" fill="none" stroke="currentColor" stroke-width="0.7" opacity="0.2" />
        <circle class="tfx-orbit tfx-orbit--slow" r="40" fill="none" stroke="currentColor" stroke-width="1.2" stroke-dasharray="10 6 3 6" opacity="0.52" />
        <circle class="tfx-orbit tfx-orbit--rev" r="31" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="22 14 8 14" opacity="0.46" />
        <circle r="21" fill="none" stroke="currentColor" stroke-width="0.8" stroke-dasharray="2 3" opacity="0.34" />
        <circle class="tfx-ripple" r="39" fill="none" stroke="currentColor" stroke-width="1" />
        <g class="tfx-orbit tfx-orbit--radar">
          <path d="M0 0 L38 -12 A40 40 0 0 1 28 28 Z" :fill="`url(#tfx-loop-wedge-${uid})`" />
          <line x1="0" y1="0" x2="38" y2="-12" stroke="currentColor" stroke-width="1.2" opacity="0.82" />
        </g>
        <circle class="tfx-beacon" r="3.2" fill="currentColor" />
      </g>
    </svg>

    <!-- 6. 底部卡 3：设备接入电路总线与电流传输数据包 -->
    <svg
      v-else-if="kind === 'card-access'"
      class="telemetry-fx__svg"
      viewBox="0 0 260 120"
      preserveAspectRatio="none"
    >
      <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
        <path d="M260 22 H214 L196 38 H128" stroke-width="1" opacity="0.22" />
        <path d="M260 48 H222 L208 58 H144" stroke-width="1" opacity="0.22" />
        <path d="M260 76 H204 L188 66 H118" stroke-width="1" opacity="0.22" />
        <path d="M260 98 H220 L202 86 H148" stroke-width="1" opacity="0.22" />

        <path class="tfx-circuit-packet tfx-circuit-packet--1" d="M260 22 H214 L196 38 H128" stroke-width="2" />
        <path class="tfx-circuit-packet tfx-circuit-packet--2" d="M260 48 H222 L208 58 H144" stroke-width="2" />
        <path class="tfx-circuit-packet tfx-circuit-packet--3" d="M260 76 H204 L188 66 H118" stroke-width="2" />
        <path class="tfx-circuit-packet tfx-circuit-packet--4" d="M260 98 H220 L202 86 H148" stroke-width="2" />
      </g>
      <g fill="currentColor">
        <circle class="tfx-blip tfx-blip--1" cx="128" cy="38" r="2.2" />
        <circle class="tfx-blip tfx-blip--2" cx="144" cy="58" r="2.2" />
        <circle class="tfx-blip tfx-blip--1" cx="118" cy="66" r="2.2" />
        <circle class="tfx-blip tfx-blip--2" cx="148" cy="86" r="2.2" />
      </g>
    </svg>

    <!-- 7. 底部卡 4：工单流转上行数据流粒子与曲线光束 -->
    <svg
      v-else
      class="telemetry-fx__svg"
      viewBox="0 0 260 120"
      preserveAspectRatio="none"
    >
      <g stroke="currentColor" fill="none">
        <path d="M0 92 C70 92, 110 56, 175 62 C215 66, 236 42, 260 36" stroke-width="0.9" opacity="0.2" />
        <path class="tfx-ecg-flow tfx-ecg-flow--spline" d="M0 92 C70 92, 110 56, 175 62 C215 66, 236 42, 260 36" stroke-width="1.9" stroke-linecap="round" />
      </g>
      <g stroke="currentColor" stroke-width="1.4" stroke-linecap="round">
        <line class="tfx-stream tfx-stream--1" x1="36" y1="104" x2="36" y2="82" />
        <line class="tfx-stream tfx-stream--2" x1="76" y1="104" x2="76" y2="80" />
        <line class="tfx-stream tfx-stream--3" x1="116" y1="104" x2="116" y2="84" />
        <line class="tfx-stream tfx-stream--4" x1="156" y1="104" x2="156" y2="78" />
        <line class="tfx-stream tfx-stream--5" x1="196" y1="104" x2="196" y2="82" />
        <line class="tfx-stream tfx-stream--6" x1="236" y1="104" x2="236" y2="78" />
      </g>
    </svg>
  </div>
</template>

<script setup>
import { useId } from 'vue'

defineProps({
  kind: {
    type: String,
    required: true,
    validator: (val) => [
      'metric-shield',
      'metric-radar',
      'metric-ecg',
      'card-alarm',
      'card-loop',
      'card-access',
      'card-flow',
    ].includes(val),
  },
})

const uid = useId()
</script>

<style scoped>
.telemetry-fx {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  overflow: hidden;
  color: var(--fx-color, #38d6ff);
  opacity: var(--fx-opacity, 0.78);
}

.telemetry-fx__svg {
  display: block;
  width: 100%;
  height: 100%;
}

.telemetry-fx__svg--right {
  opacity: 0.9;
}

.tfx-orbit {
  transform-box: fill-box;
  transform-origin: center;
  will-change: transform;
}

.tfx-orbit--slow {
  animation: tfxSpin 14s linear infinite;
}

.tfx-orbit--rev {
  animation: tfxSpin 9s linear infinite reverse;
}

.tfx-orbit--radar {
  transform-box: view-box;
  transform-origin: 0 0;
  will-change: transform;
  animation: tfxSpin 3.8s linear infinite;
}

.tfx-shield-scan {
  will-change: transform, opacity;
  animation: tfxShieldScan 3.2s ease-in-out infinite;
}

.tfx-ripple {
  transform-box: fill-box;
  transform-origin: center;
  will-change: transform, opacity;
  animation: tfxRipple 3s cubic-bezier(0.16, 1, 0.3, 1) infinite;
}

.tfx-blip {
  will-change: opacity;
  animation: tfxBlip 2.4s ease-in-out infinite;
}

.tfx-blip--2 {
  animation-delay: 1.2s;
}

.tfx-ecg-flow {
  stroke-dasharray: 46 220;
  stroke-dashoffset: 266;
  filter: drop-shadow(0 0 5px currentColor);
  will-change: stroke-dashoffset;
  animation: tfxDashFlow 2.6s linear infinite;
}

.tfx-ecg-flow--wide {
  stroke-dasharray: 64 290;
  stroke-dashoffset: 354;
  animation: tfxDashFlowWide 3.1s linear infinite;
}

.tfx-ecg-flow--spline {
  stroke-dasharray: 56 260;
  stroke-dashoffset: 316;
  animation: tfxDashFlowSpline 3.2s linear infinite;
}

.tfx-beacon {
  transform-box: fill-box;
  transform-origin: center;
  will-change: transform, opacity;
  animation: tfxBeacon 1.9s ease-in-out infinite;
}

.tfx-wave-drift {
  will-change: opacity;
  animation: tfxWaveBreath 3.6s ease-in-out infinite;
}

.tfx-circuit-packet {
  stroke-dasharray: 18 160;
  stroke-dashoffset: 178;
  filter: drop-shadow(0 0 4px currentColor);
  will-change: stroke-dashoffset;
  animation: tfxPacketFlow 2.8s linear infinite;
}

.tfx-circuit-packet--2 {
  animation-duration: 3.3s;
  animation-delay: -0.9s;
}

.tfx-circuit-packet--3 {
  animation-duration: 2.5s;
  animation-delay: -1.7s;
}

.tfx-circuit-packet--4 {
  animation-duration: 3.6s;
  animation-delay: -0.4s;
}

.tfx-stream {
  opacity: 0;
  will-change: transform, opacity;
  animation: tfxRise 2.8s ease-out infinite;
}

.tfx-stream--2 {
  animation-delay: 0.45s;
}

.tfx-stream--3 {
  animation-delay: 0.9s;
}

.tfx-stream--4 {
  animation-delay: 1.35s;
}

.tfx-stream--5 {
  animation-delay: 1.8s;
}

.tfx-stream--6 {
  animation-delay: 2.25s;
}

@keyframes tfxSpin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

@keyframes tfxShieldScan {
  0%,
  100% {
    transform: translateY(-14px);
    opacity: 0.25;
  }
  50% {
    transform: translateY(15px);
    opacity: 0.95;
  }
}

@keyframes tfxRipple {
  0% {
    transform: scale(0.28);
    opacity: 0.72;
  }
  100% {
    transform: scale(1.08);
    opacity: 0;
  }
}

@keyframes tfxBlip {
  0%,
  100% {
    opacity: 0.22;
  }
  45% {
    opacity: 0.95;
  }
}

@keyframes tfxDashFlow {
  from {
    stroke-dashoffset: 266;
  }
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes tfxDashFlowWide {
  from {
    stroke-dashoffset: 354;
  }
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes tfxDashFlowSpline {
  from {
    stroke-dashoffset: 316;
  }
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes tfxPacketFlow {
  from {
    stroke-dashoffset: 0;
  }
  to {
    stroke-dashoffset: -178;
  }
}

@keyframes tfxBeacon {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.85);
  }
  50% {
    opacity: 1;
    transform: scale(1.45);
  }
}

@keyframes tfxWaveBreath {
  0%,
  100% {
    opacity: 0.78;
  }
  50% {
    opacity: 1;
  }
}

@keyframes tfxRise {
  0% {
    transform: translateY(14px);
    opacity: 0;
  }
  25% {
    opacity: 0.78;
  }
  85% {
    opacity: 0.24;
  }
  100% {
    transform: translateY(-54px);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .telemetry-fx *,
  .telemetry-fx *::before,
  .telemetry-fx *::after {
    animation: none !important;
  }
}
</style>
