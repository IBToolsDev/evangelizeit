<template>
	<FormSheet :open="open" :title="church.name" size="sm" @close="emit('close')">
		<dl class="grid gap-4 text-lg">
			<div class="flex gap-3">
				<span class="lucide-map-pin mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<div>
					<dt class="sr-only">{{ __("Address") }}</dt>
					<dd class="text-ink-gray-8">{{ church.address }}</dd>
				</div>
			</div>
			<div class="flex gap-3">
				<span class="lucide-clock mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<div>
					<dt class="sr-only">{{ __("Services") }}</dt>
					<dd v-for="service in church.services" :key="service" class="text-ink-gray-8">{{ service }}</dd>
				</div>
			</div>
			<div class="flex gap-3">
				<span class="lucide-external-link mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<div>
					<dt class="sr-only">{{ __("Website") }}</dt>
					<dd class="text-ink-blue-link">{{ church.website }}</dd>
				</div>
			</div>
		</dl>
		<p class="mt-5 text-p-base text-ink-gray-6">{{ __("You do not need an account to visit.") }}</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { church } from "@/data/pages";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";

defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();
</script>
