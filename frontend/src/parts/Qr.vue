<template>
	<!-- Always dark on white, so a camera reads it in both themes. -->
	<svg :viewBox="`0 0 ${count + 8} ${count + 8}`" class="block w-full rounded-5 bg-white" role="img" :aria-label="__('QR code for {0}', [label])">
		<path :d="path" fill="#171717" />
	</svg>
</template>

<script setup lang="ts">
import qrcode from "qrcode-generator";
import { computed } from "vue";

const props = defineProps<{ text: string; label: string }>();

const code = computed(() => {
	const qr = qrcode(0, "M");
	qr.addData(props.text);
	qr.make();
	return qr;
});
const count = computed(() => code.value.getModuleCount());
const path = computed(() => {
	let d = "";
	for (let row = 0; row < count.value; row++) {
		for (let column = 0; column < count.value; column++) {
			if (code.value.isDark(row, column)) d += `M${column + 4} ${row + 4}h1v1h-1z`;
		}
	}
	return d;
});
</script>
