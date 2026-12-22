<template>
	<FormSheet :open="open" :title="church.name" size="sm" @close="emit('close')">
		<p v-if="church.contactLine" class="flex gap-3 text-lg text-ink-gray-8">
			<span class="lucide-phone mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />{{ church.contactLine }}
		</p>
		<p class="text-p-base text-ink-gray-6" :class="church.contactLine ? 'mt-5' : ''">{{ __("You are welcome to visit. You do not need an account.") }}</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { church } from "@/data/pages";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";

defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();
</script>
