<template>
	<!-- The page's own image, else a flat picture drawn from the subject. templates/guest/cover.html has the same. -->
	<img v-if="image" :src="image" alt="" class="block size-full object-cover" />
	<svg v-else viewBox="0 0 320 200" preserveAspectRatio="xMidYMid slice" class="block size-full" aria-hidden="true">
		<template v-if="kind === 'road'">
			<rect width="320" height="200" fill="#ffd9bd" />
			<circle cx="214" cy="78" r="34" fill="#fff4e6" />
			<path d="M0 104 C60 78 118 92 168 100 S270 84 320 98 V200 H0Z" fill="#f7a469" />
			<path d="M0 132 C70 108 140 126 196 122 S290 120 320 112 V200 H0Z" fill="#e8520c" />
			<path d="M0 168 C90 138 210 152 320 140 V200 H0Z" fill="#8f2d05" />
			<path d="M120 200 C150 168 236 166 214 142 C198 126 164 130 196 112 L206 112 C186 130 232 124 240 144 C252 172 196 176 200 200Z" fill="#fff4e6" />
		</template>
		<template v-else-if="kind === 'door'">
			<rect width="320" height="200" fill="#23313f" />
			<path d="M128 200 L128 46 L192 46 L192 200Z" fill="#ffe9b8" />
			<path d="M128 200 L128 46 L168 60 L168 200Z" fill="#3b4d5e" />
			<circle cx="160" cy="132" r="3" fill="#ffe9b8" />
			<path d="M168 200 L192 200 L262 200 L192 128Z" fill="#ffe9b8" opacity=".35" />
		</template>
		<template v-else-if="kind === 'story'">
			<rect width="320" height="200" fill="#d8e7df" />
			<path d="M70 44 H226 a18 18 0 0 1 18 18 V112 a18 18 0 0 1 -18 18 H132 L104 156 L108 130 H70 a18 18 0 0 1 -18 -18 V62 a18 18 0 0 1 18 -18Z" fill="#1f6a4b" />
			<path d="M82 72 H214 M82 92 H188 M82 110 H150" stroke="#d8e7df" stroke-width="7" stroke-linecap="round" />
		</template>
		<template v-else-if="kind === 'star'">
			<rect width="320" height="200" fill="#1d2a4a" />
			<circle cx="58" cy="40" r="1.6" fill="#fff" /><circle cx="250" cy="30" r="1.4" fill="#fff" /><circle cx="286" cy="88" r="1.2" fill="#fff" /><circle cx="34" cy="110" r="1.2" fill="#fff" /><circle cx="120" cy="22" r="1.1" fill="#fff" />
			<path d="M160 22 L168 58 L204 66 L168 74 L160 110 L152 74 L116 66 L152 58Z" fill="#ffd27a" />
			<path d="M0 168 C80 150 230 152 320 164 V200 H0Z" fill="#2e3f66" />
			<path d="M128 176 V150 L160 128 L192 150 V176Z" fill="#f3e2c0" /><rect x="152" y="156" width="16" height="20" rx="8" fill="#1d2a4a" />
		</template>
		<template v-else>
			<rect width="320" height="200" fill="#bfd9ee" />
			<path d="M0 156 C80 136 220 140 320 152 V200 H0Z" fill="#7fae8b" />
			<path d="M112 168 V104 L166 72 L220 104 V168Z" fill="#fff" />
			<path d="M104 108 L166 70 L228 108 L222 114 L166 80 L110 114Z" fill="#284b63" />
			<path d="M152 74 V46 L166 26 L180 46 V74Z" fill="#fff" />
			<path d="M148 50 L166 22 L184 50Z" fill="#284b63" />
			<rect x="156" y="132" width="20" height="36" rx="10" fill="#284b63" />
			<rect x="126" y="122" width="14" height="22" rx="7" fill="#bfd9ee" /><rect x="192" y="122" width="14" height="22" rx="7" fill="#bfd9ee" />
		</template>
	</svg>
</template>

<script setup lang="ts">
import type { CoverKind } from "@/data/pages";

defineProps<{ kind: CoverKind; image?: string }>();
</script>
