<template>
	<div class="flex flex-col items-center rounded-7 border border-dashed border-outline-gray-3 px-6 py-8 text-center">
		<span class="flex size-12 items-center justify-center rounded-full bg-surface-gray-2 text-ink-gray-7">
			<span :class="icon" class="size-6" aria-hidden="true" />
		</span>
		<p class="mt-3 text-xl-semibold text-ink-gray-9">{{ title }}</p>
		<p v-if="text" class="mt-1 max-w-[26rem] text-p-lg text-ink-gray-6">{{ text }}</p>
		<slot />
	</div>
</template>

<script setup lang="ts">
defineProps<{ icon: string; title: string; text?: string }>();
</script>
