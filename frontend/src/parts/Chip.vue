<template>
	<button
		type="button"
		class="inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full px-4 text-lg"
		:class="pressed ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8 hover:bg-surface-gray-3'"
		:aria-pressed="pressed"
	>
		<slot />
	</button>
</template>

<script setup lang="ts">
defineProps<{ pressed?: boolean }>();
</script>
