<template>
	<!-- Everyone counts as an adult until someone taps this. It stays quiet, so that it never holds anyone up. -->
	<Checkbox v-model="isMinor" size="md" padded class="-ms-3 min-h-11 w-fit">
		<template #label>
			<span :class="isMinor ? 'text-ink-gray-8' : 'text-ink-gray-5'">{{ label || __("Under {0}?", [boot.member.adult_age]) }}</span>
		</template>
	</Checkbox>
</template>

<script setup lang="ts">
import { Checkbox } from "frappe-ui";

import { boot } from "@/data/boot";
import { __ } from "@/data/translate";

/** The label in the friend's language. Without one, it is in the member's. */
defineProps<{ label?: string }>();
const isMinor = defineModel<boolean>({ required: true });
</script>
