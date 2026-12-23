<template>
	<div class="flex flex-col items-center rounded-7 border border-dashed border-outline-gray-3 px-6 py-8 text-center">
		<Art :name="art" class="w-24" />
		<p class="mt-4 text-xl-semibold text-ink-gray-9">{{ title }}</p>
		<p v-if="text" class="mt-1 max-w-[26rem] text-p-lg text-ink-gray-6">{{ text }}</p>
		<slot />
	</div>
</template>

<script setup lang="ts">
import Art, { type ArtName } from "./Art.vue";

defineProps<{ art: ArtName; title: string; text?: string }>();
</script>
