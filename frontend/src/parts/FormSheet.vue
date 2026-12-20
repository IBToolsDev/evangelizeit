<template>
	<!-- A bottom sheet on a phone, a dialog on a desk. The main button always stays in view. -->
	<BottomSheet v-if="isMobile" :open="open" :title="title" @update:open="(value: boolean) => !value && emit('close')">
		<div class="px-5 pt-1" :class="$slots.actions ? 'pb-4' : 'pb-[max(1.5rem,env(safe-area-inset-bottom))]'"><slot /></div>
		<div
			v-if="$slots.actions"
			class="sticky bottom-0 z-10 border-t border-outline-gray-1 bg-surface-base px-5 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3"
		>
			<slot name="actions" />
		</div>
	</BottomSheet>
	<Dialog v-else :open="open" :title="title" :size="size" @update:open="(value: boolean) => !value && emit('close')">
		<slot />
		<template v-if="$slots.actions" #actions>
			<div class="w-full"><slot name="actions" /></div>
		</template>
	</Dialog>
</template>

<script setup lang="ts">
import { BottomSheet, Dialog } from "frappe-ui";

import { isMobile } from "@/ui";

withDefaults(defineProps<{ open: boolean; title?: string; size?: "sm" | "md" | "lg" | "xl" }>(), { title: "", size: "md" });
const emit = defineEmits<{ close: [] }>();
</script>
