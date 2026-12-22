<template>
	<!-- The member hands the phone to a friend: one thought on each card, then a reply. -->
	<div v-if="!presentation" class="fixed inset-0 flex flex-col items-center justify-center bg-surface-base px-8 text-center">
		<Mark class="size-12" :class="{ breathing: isLoading }" />
		<p v-if="isLoading" class="mt-6 text-p-xl text-ink-gray-6" role="status">{{ __("Loading") }}</p>
		<template v-else>
			<h1 class="mt-6 text-balance text-[1.7rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ __("This page is not here") }}</h1>
			<p class="mt-3 max-w-[24rem] text-p-xl text-ink-gray-6">{{ problem }}</p>
			<div class="mt-6 flex flex-wrap justify-center gap-2">
				<Button size="lg" variant="solid" class="min-h-12 px-6 text-lg-medium" :label="__('Try again')" @click="load()" />
				<Button size="lg" class="min-h-12 px-6 text-lg-medium" :label="__('Back to Share')" @click="router.push('/share')" />
			</div>
		</template>
	</div>
	<div v-else class="fixed inset-0 flex flex-col bg-surface-base">
		<header class="flex items-center gap-2 px-4 pb-2 pt-[max(0.75rem,env(safe-area-inset-top))]">
			<RouterLink
				to="/share"
				class="flex size-11 shrink-0 items-center justify-center rounded-full text-ink-gray-7 hover:bg-surface-gray-2"
				:aria-label="__('Stop presenting')"
			>
				<span class="lucide-x size-5" aria-hidden="true" />
			</RouterLink>
			<div class="min-w-0 flex-1">
				<Select
					v-if="hasChapters"
					class="w-full"
					size="md"
					variant="ghost"
					:model-value="String(at)"
					:options="chapters"
					:aria-label="__('Chapter')"
					@update:model-value="(value) => show(Number(value), 'instant')"
				/>
				<div v-else class="flex gap-1.5 px-1" aria-hidden="true">
					<span
						v-for="index in total"
						:key="index"
						class="h-1 flex-1 rounded-full"
						:class="index - 1 <= at ? 'bg-accent' : 'bg-surface-gray-3'"
						style="transition: background-color 0.25s"
					/>
				</div>
			</div>
			<Select
				v-if="languages.length > 1"
				v-model="language"
				class="w-[8.5rem] shrink-0"
				size="md"
				variant="ghost"
				:options="languages"
				:aria-label="__('Language')"
			>
				<template #prefix><span class="lucide-languages size-4 text-ink-gray-6" aria-hidden="true" /></template>
			</Select>
		</header>
		<main
			ref="track"
			class="snap-row flex min-h-0 flex-1"
			tabindex="0"
			:lang="presentation.language"
			:aria-label="presentation.title"
			@scroll.passive="onScroll"
			@keydown="onKeydown"
		>
			<section
				v-for="(step, index) in presentation.steps"
				:key="index"
				class="flex w-full shrink-0 flex-col overflow-y-auto px-7 pb-6 lg:px-[max(1.75rem,calc(50%-19rem))]"
				:tabindex="Math.abs(index - at) <= 1 ? 0 : -1"
				:aria-label="step.heading || step.reference || presentation.title"
			>
				<!-- A long book has many chapters, so only the ones beside the open chapter are drawn. -->
				<template v-if="Math.abs(index - at) <= 1">
					<template v-if="index === 0">
						<div v-if="!step.color" class="mt-2 h-[min(34dvh,20rem)] shrink-0 overflow-hidden rounded-8">
							<Cover :kind="page?.cover ?? 'story'" :image="page?.image" />
						</div>
						<div class="mb-4 mt-6">
							<p v-if="step.heading && step.heading !== presentation.title" class="mb-1 text-lg-medium text-accent-ink">{{ presentation.title }}</p>
							<h1 class="text-balance text-[2rem] font-semibold leading-[1.12] tracking-tight text-ink-gray-9">
								{{ step.heading || presentation.title }}
							</h1>
						</div>
						<StepText :step="step" hide-heading />
					</template>
					<div v-else class="my-auto py-4"><StepText :step="step" /></div>
				</template>
			</section>
			<section
				v-if="asksForReply"
				class="flex w-full shrink-0 flex-col overflow-y-auto px-6 pb-6 lg:px-[max(1.75rem,calc(50%-16rem))]"
				:aria-label="presentation.words.ask"
			>
				<ReplyForm :key="slug" :page="slug" :language="presentation.language" :words="presentation.words" />
			</section>
		</main>
		<footer class="flex items-center justify-between gap-3 border-t border-outline-gray-1 px-5 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3">
			<span class="min-w-0 text-base leading-snug text-ink-gray-6">
				<template v-if="hasSharer">{{ presentation.words.by }}<br /></template>
				<button
					v-if="church.hasName"
					class="inline-flex min-h-11 items-center text-start font-medium text-ink-gray-8 underline decoration-outline-gray-3 underline-offset-4"
					@click="isChurchOpen = true"
				>
					{{ church.name }}
				</button>
			</span>
			<Button
				v-if="at < total - 1"
				size="lg"
				variant="solid"
				class="min-h-11 shrink-0"
				icon-right="lucide-arrow-right rtl:-scale-x-100"
				:label="presentation.words.next"
				@click="show(at + 1)"
			/>
		</footer>
		<ChurchSheet :open="isChurchOpen" @close="isChurchOpen = false" />
	</div>
</template>

<script setup lang="ts">
import { Button, Select } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { ApiError } from "@/data/api";
import { boot } from "@/data/boot";
import { isMinorMember } from "@/data/friends";
import { isSafeMode } from "@/data/member";
import { type PresentedPage, church, getPage, loadPresentation } from "@/data/pages";
import { __ } from "@/data/translate";
import Cover from "@/parts/Cover.vue";
import Mark from "@/parts/Mark.vue";
import ReplyForm from "@/parts/ReplyForm.vue";
import StepText from "@/parts/StepText.vue";
import ChurchSheet from "@/sheets/ChurchSheet.vue";

// More steps than this, and a list of chapters takes the place of the marks.
const MOST_MARKS = 12;

const route = useRoute();
const router = useRouter();

const slug = computed(() => String(route.params.slug));
const page = computed(() => getPage(slug.value));
const presented = ref<PresentedPage | null>(null);
const isLoading = ref(true);
const problem = ref("");
const track = ref<HTMLElement | null>(null);
const at = ref(0);
const language = ref("");
const isChurchOpen = ref(false);

const presentation = computed(() => presented.value?.languages.find((item) => item.language === language.value));
const languages = computed(() => (presented.value?.languages ?? []).map((item) => ({ label: item.label, value: item.language })));
/** A member under the adult age sends no friend's details, so that friend answers on their own phone through the link. */
const asksForReply = computed(() => Boolean(presentation.value?.asks_for_reply) && !isMinorMember.value);
const total = computed(() => (presentation.value ? presentation.value.steps.length + Number(asksForReply.value) : 0));
const hasChapters = computed(() => total.value > MOST_MARKS);
const chapters = computed(() => {
	if (!presentation.value) return [];
	const steps = presentation.value.steps.map((step, index) => step.heading || step.reference || String(index + 1));
	if (asksForReply.value) steps.push(presentation.value.words.ask);
	return steps.map((label, index) => ({ label, value: String(index) }));
});
const hasSharer = computed(() => boot.member.name_on_links && !isSafeMode.value && Boolean(presentation.value?.words.by));

watch(slug, load, { immediate: true });
// Another language can have fewer steps.
watch(language, () => nextTick(() => show(Math.min(at.value, total.value - 1), "instant")));

async function load(): Promise<void> {
	const opening = slug.value;
	presented.value = null;
	isLoading.value = true;
	at.value = 0;
	try {
		const opened = await loadPresentation(opening);
		if (opening !== slug.value) return;
		language.value = opened.language;
		presented.value = opened;
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		problem.value = error.message;
	} finally {
		isLoading.value = false;
	}
}

function onScroll(): void {
	if (track.value) at.value = Math.round(Math.abs(track.value.scrollLeft) / track.value.clientWidth);
}

function show(index: number, behavior: ScrollBehavior = "smooth"): void {
	if (!track.value) return;
	track.value.scrollTo({ left: getDirection() * index * track.value.clientWidth, behavior });
}

function onKeydown(event: KeyboardEvent): void {
	if (event.target instanceof Element && event.target.closest("input, textarea, [role=combobox]")) return;
	const step = { ArrowRight: getDirection(), ArrowLeft: -getDirection() }[event.key];
	if (!step) return;
	event.preventDefault();
	show(Math.min(Math.max(at.value + step, 0), total.value - 1));
}

function getDirection(): number {
	return track.value && getComputedStyle(track.value).direction === "rtl" ? -1 : 1;
}
</script>
