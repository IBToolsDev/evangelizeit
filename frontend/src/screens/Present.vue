<template>
	<!-- The member hands the phone to a friend: one thought on each card, then a reply. -->
	<div v-if="!page" class="fixed inset-0 flex flex-col items-center justify-center bg-surface-base px-8 text-center">
		<Mark class="size-12" />
		<h1 class="mt-6 text-balance text-[1.7rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ __("This page is not here") }}</h1>
		<p class="mt-3 max-w-[24rem] text-p-xl text-ink-gray-6">{{ __("It may have been removed. Choose another page to present.") }}</p>
		<Button size="lg" variant="solid" class="mt-6 min-h-12 px-6 text-lg-medium" :label="__('Back to Share')" @click="router.push('/share')" />
	</div>
	<div v-else class="fixed inset-0 flex flex-col bg-surface-base">
		<header class="flex items-center gap-3 px-4 pb-2 pt-[max(0.75rem,env(safe-area-inset-top))]">
			<RouterLink
				to="/share"
				class="flex size-11 shrink-0 items-center justify-center rounded-full text-ink-gray-7 hover:bg-surface-gray-2"
				:aria-label="__('Stop presenting')"
			>
				<span class="lucide-x size-5" aria-hidden="true" />
			</RouterLink>
			<div class="flex flex-1 gap-1.5 ps-1" aria-hidden="true">
				<span
					v-for="index in total"
					:key="index"
					class="h-1 flex-1 rounded-full"
					:class="index - 1 <= at ? 'bg-accent' : 'bg-surface-gray-3'"
					style="transition: background-color 0.25s"
				/>
			</div>
			<Select v-model="language" class="w-[8.5rem] shrink-0" size="md" variant="ghost" :options="PRESENT_LANGUAGES" :aria-label="__('Language')">
				<template #prefix><span class="lucide-languages size-4 text-ink-gray-6" aria-hidden="true" /></template>
			</Select>
		</header>
		<div ref="track" class="snap-row flex min-h-0 flex-1" @scroll.passive="onScroll">
			<section
				v-for="(step, index) in presentation.steps"
				:key="index"
				class="flex w-full shrink-0 flex-col overflow-y-auto px-7 pb-6 lg:px-[max(1.75rem,calc(50%-19rem))]"
				:aria-label="step.reference || step.heading"
			>
				<template v-if="index === 0">
					<div class="mt-2 h-[min(40dvh,22rem)] shrink-0 overflow-hidden rounded-8"><Cover :kind="page.cover" /></div>
					<p class="mt-6 text-lg-medium text-accent-ink">{{ presentation.title }}</p>
					<h1 class="mt-1 text-balance text-[2rem] font-semibold leading-[1.12] tracking-tight text-ink-gray-9">{{ step.heading }}</h1>
					<p class="mt-3 text-p-xl text-ink-gray-6">{{ step.body }}</p>
				</template>
				<div v-else class="my-auto py-4">
					<template v-if="step.reference">
						<p class="text-lg-medium text-accent-ink">{{ step.reference }}</p>
						<blockquote class="mt-4 text-balance text-[1.7rem] font-semibold leading-[1.28] tracking-tight text-ink-gray-9 lg:text-[2rem]">
							{{ step.verse_text }}
						</blockquote>
					</template>
					<h2 v-else class="text-balance text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ step.heading }}</h2>
					<p class="mt-6 text-p-2xl text-ink-gray-6">{{ step.body }}</p>
				</div>
			</section>
			<section class="flex w-full shrink-0 flex-col overflow-y-auto px-7 pb-6 lg:px-[max(1.75rem,calc(50%-19rem))]" :aria-label="words.nowTitle">
				<div class="my-auto py-4">
					<h2 class="text-balance text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ words.nowTitle }}</h2>
					<p class="mt-5 text-p-2xl text-ink-gray-7">{{ words.nowText }}</p>
				</div>
			</section>
			<section class="flex w-full shrink-0 flex-col overflow-y-auto px-6 pb-6 lg:px-[max(1.75rem,calc(50%-16rem))]" :aria-label="words.ask">
				<div v-if="!sent" class="my-auto py-4">
					<p class="mb-4 flex items-start gap-2 rounded-6 bg-surface-gray-2 px-3.5 py-2.5 text-p-base text-ink-gray-7">
						<span class="lucide-smartphone mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
							__("Hand the phone to your friend for this part. The answer goes to you and your church.")
						}}
					</p>
					<h2 class="text-balance text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ words.ask }}</h2>
					<p class="mt-1 text-lg text-ink-gray-6">{{ words.hint }}</p>
					<ul class="mt-5 space-y-2.5">
						<li v-for="option in options" :key="option.key">
							<button
								class="flex min-h-16 w-full items-center gap-4 rounded-7 px-4 text-start text-xl-medium"
								:class="picked.includes(option.key) ? 'bg-accent-wash text-ink-gray-9 ring-2 ring-accent' : 'bg-surface-gray-2 text-ink-gray-8'"
								:aria-pressed="picked.includes(option.key)"
								@click="toggle(option.key)"
							>
								<span :class="option.icon" class="size-6 shrink-0 text-accent" aria-hidden="true" /><span class="flex-1">{{ option.label }}</span>
								<span v-if="picked.includes(option.key)" class="lucide-check size-5 text-accent-ink" aria-hidden="true" />
							</button>
						</li>
					</ul>
					<div v-if="picked.length" class="mt-6 grid gap-3">
						<TextInput v-model="firstName" size="lg" :label="words.name" required />
						<TextInput
							v-model="contact"
							size="lg"
							:label="words.contact"
							:description="needsContact ? words.contactHint : ''"
							:required="needsContact"
						/>
						<TextInput v-if="picked.includes('visit')" v-model="address" size="lg" :label="words.address" :description="words.addressHint" />
						<Checkbox v-if="hasReach" v-model="isAdult" size="md" :label="words.adult" />
						<Checkbox v-if="contact.trim() && isAdult" v-model="churchNews" size="md" :label="words.news" />
						<p class="text-p-base text-ink-gray-6">{{ words.promise }}</p>
						<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="words.send" :disabled="!canSend" @click="send()" />
					</div>
				</div>
				<div v-else class="my-auto py-4">
					<span class="flex size-14 items-center justify-center rounded-full bg-accent text-white"><span class="lucide-check size-7" aria-hidden="true" /></span>
					<h2 class="mt-5 text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">
						{{ firstName.trim() ? `${words.thanks}, ${firstName.trim()}.` : `${words.thanks}.` }}
					</h2>
					<p class="mt-3 text-p-2xl text-ink-gray-6">{{ words.after }}</p>
					<Button
						size="lg"
						variant="outline"
						class="mt-6 min-h-12 px-5 text-lg-medium"
						icon-left="lucide-book-open"
						:label="words.read"
						@click="toast.success(__('Opens John 1 in the King James Version'))"
					/>
					<div class="mt-8 rounded-7 bg-surface-gray-2 px-4 py-3.5">
						<p class="text-p-base text-ink-gray-7">{{ words.keepShown }}</p>
					</div>
				</div>
			</section>
		</div>
		<footer class="flex items-center justify-between gap-3 border-t border-outline-gray-1 px-5 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3">
			<span class="min-w-0 text-base leading-snug text-ink-gray-6">
				<template v-if="boot.member.name_on_links && !isSafeMode">{{ words.by }}<br /></template>
				<button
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
				:label="words.next"
				@click="move(1)"
			/>
		</footer>
		<ChurchSheet :open="isChurchOpen" @close="isChurchOpen = false" />
	</div>
</template>

<script setup lang="ts">
import { Button, Checkbox, Select, TextInput, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { isSafeMode } from "@/data/member";
import { PRESENT_LANGUAGES, church, getPage, getPresentWords, getPresentation } from "@/data/pages";
import { type Want, addReply } from "@/data/replies";
import { __ } from "@/data/translate";
import Cover from "@/parts/Cover.vue";
import Mark from "@/parts/Mark.vue";
import ChurchSheet from "@/sheets/ChurchSheet.vue";
import { showError } from "@/ui";

type Answer = Exclude<Want, "contact">;

const route = useRoute();
const router = useRouter();
const ICONS: Record<Answer, string> = {
	trusted: "lucide-sparkles",
	question: "lucide-circle-help",
	pray: "lucide-heart",
	visit: "lucide-house",
};

const page = computed(() => getPage(String(route.params.slug)));
const track = ref<HTMLElement | null>(null);
const at = ref(0);
const language = ref("en");
const picked = ref<Answer[]>([]);
const firstName = ref("");
const contact = ref("");
const address = ref("");
const isAdult = ref(false);
const churchNews = ref(false);
const sent = ref(false);
const isChurchOpen = ref(false);

const presentation = computed(() => getPresentation(String(route.params.slug), language.value));
const words = computed(() => getPresentWords(language.value, boot.user.first_name));
const options = computed(() => (Object.keys(ICONS) as Answer[]).map((key) => ({ key, icon: ICONS[key], label: words.value.options[key] })));
const total = computed(() => presentation.value.steps.length + 2);
const needsContact = computed(() => picked.value.includes("question") || picked.value.includes("visit"));
const hasReach = computed(() => Boolean(contact.value.trim() || address.value.trim()));
const canSend = computed(
	() => Boolean(firstName.value.trim()) && (!needsContact.value || Boolean(contact.value.trim())) && (!hasReach.value || isAdult.value),
);

function toggle(key: Answer): void {
	picked.value = picked.value.includes(key) ? picked.value.filter((value) => value !== key) : [...picked.value, key];
}

function onScroll(): void {
	if (track.value) at.value = Math.round(Math.abs(track.value.scrollLeft) / track.value.clientWidth);
}

function move(step: number): void {
	if (!track.value) return;
	const direction = getComputedStyle(track.value).direction === "rtl" ? -1 : 1;
	track.value.scrollTo({ left: direction * (at.value + step) * track.value.clientWidth, behavior: "smooth" });
}

async function send(): Promise<void> {
	try {
		await addReply({
			first_name: firstName.value.trim(),
			wants: [...picked.value],
			contact: contact.value.trim(),
			address: address.value.trim(),
			source_label: __("Shown by {0}, {1}", [boot.user.first_name, page.value?.title ?? ""]),
		});
		sent.value = true;
	} catch (error) {
		showError(error);
	}
}
</script>
