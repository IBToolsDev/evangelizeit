<template>
	<div class="flex min-h-11 items-center justify-between gap-3">
		<h2 class="text-xl-semibold text-ink-gray-9">{{ title }}</h2>
		<slot />
	</div>
</template>

<script setup lang="ts">
defineProps<{ title: string }>();
</script>
