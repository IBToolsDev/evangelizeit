<template>
	<!-- One step of a page: a colour, a verse, the text and a question. -->
	<div class="grid gap-5">
		<div
			v-if="step.colour"
			class="h-[min(24dvh,16rem)] rounded-8 border border-outline-gray-2"
			:style="{ backgroundColor: step.colour }"
			aria-hidden="true"
		/>
		<h2 v-if="step.heading && !hideHeading" class="text-balance text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">
			{{ step.heading }}
		</h2>
		<p v-if="step.reference" class="text-lg-medium text-accent-ink">{{ step.reference }}</p>
		<blockquote v-if="step.verse_text" class="font-semibold tracking-tight text-ink-gray-9" :class="verseSize">{{ step.verse_text }}</blockquote>
		<!-- eslint-disable-next-line vue/no-v-html -- the server made this HTML safe (eit_page.py render_text) -->
		<div v-if="step.body" class="step-body text-p-xl text-ink-gray-7" v-html="step.body" />
		<p v-if="step.question" class="text-p-2xl font-medium text-ink-gray-9">{{ step.question }}</p>
		<a
			v-if="step.link_url"
			:href="step.link_url"
			target="_blank"
			rel="noopener noreferrer"
			class="break-all text-lg text-ink-gray-8 underline decoration-outline-gray-3 underline-offset-4"
			>{{ step.link_url }}</a
		>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue";

import type { Step } from "@/data/pages";

const props = defineProps<{ step: Step; hideHeading?: boolean }>();

const verseSize = computed(() =>
	props.step.verse_text.length > 180 ? "text-[1.3rem] leading-[1.45] lg:text-[1.5rem]" : "text-balance text-[1.7rem] leading-[1.28] lg:text-[2rem]",
);
</script>

<style scoped>
.step-body :deep(> * + *) {
	margin-top: 1em;
}
.step-body :deep(ul),
.step-body :deep(ol) {
	padding-inline-start: 1.4em;
}
.step-body :deep(ul) {
	list-style: disc;
}
.step-body :deep(ol) {
	list-style: decimal;
}
.step-body :deep(li + li) {
	margin-top: 0.4em;
}
.step-body :deep(h2),
.step-body :deep(h3) {
	color: var(--ink-gray-9);
	font-size: 1.2em;
	font-weight: 600;
}
.step-body :deep(blockquote) {
	border-inline-start: 3px solid var(--outline-gray-2);
	padding-inline-start: 1rem;
}
.step-body :deep(a) {
	text-decoration: underline;
}
</style>
