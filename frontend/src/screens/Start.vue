<template>
	<!-- The first minute: a few first names, then straight to prayer. -->
	<div class="fixed inset-0 flex flex-col overflow-y-auto bg-surface-base">
		<main
			class="mx-auto flex w-full max-w-[30rem] flex-1 flex-col px-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-[max(2.5rem,env(safe-area-inset-top))]"
		>
			<Mark class="size-14" />
			<h1 class="mt-7 text-balance text-[2.1rem] font-semibold leading-[1.1] tracking-tight text-ink-gray-9">{{ __("Who are you praying for?") }}</h1>
			<p class="mt-3 text-p-xl text-ink-gray-6">{{ __("Start with the people God has put near you. A first name is enough.") }}</p>
			<form class="mt-7 flex gap-2" @submit.prevent="add()">
				<TextInput v-model="name" size="lg" class="tall flex-1" :placeholder="__('First name')" :aria-label="__('First name')" :maxlength="40" />
				<Button type="submit" size="lg" variant="subtle" class="min-h-12 px-5 text-lg-medium" :label="__('Add')" :disabled="!name.trim()" />
			</form>
			<p v-if="hint" class="mt-2 text-p-base text-ink-red-7" role="alert">{{ hint }}</p>
			<ul class="mt-5 space-y-1">
				<li v-for="(firstName, index) in names" :key="firstName" class="flex min-h-14 items-center gap-3.5">
					<Face :name="firstName" :tone="TONES[index % TONES.length]" :size="42" class="pop" />
					<span class="min-w-0 flex-1 truncate text-xl-medium text-ink-gray-9">{{ firstName }}</span>
					<button class="flex size-11 items-center justify-center text-ink-gray-6" :aria-label="__('Remove {0}', [firstName])" @click="names.splice(index, 1)">
						<span class="lucide-x size-5" aria-hidden="true" />
					</button>
				</li>
				<!-- Room for the next names. -->
				<li v-for="index in Math.max(0, 3 - names.length)" :key="index" class="flex min-h-14 items-center gap-3.5" :class="FADES[names.length + index - 1]" aria-hidden="true">
					<span class="size-[42px] shrink-0 rounded-full border-2 border-dashed border-outline-gray-3" />
					<span class="h-2.5 w-24 rounded-full bg-surface-gray-3" />
				</li>
			</ul>
			<div class="mt-auto pt-8">
				<p class="flex items-start gap-2.5 text-p-lg text-ink-gray-6">
					<span :class="isMinorMember ? 'lucide-smartphone' : 'lucide-lock'" class="mt-1 size-4 shrink-0" aria-hidden="true" />{{
						isMinorMember
							? __("Under {0}, your list stays on this phone only.", [boot.member.adult_age])
							: __("Private to you. Church leaders cannot open it in the app.")
					}}
				</p>
				<p v-if="isIphone" class="mt-4 flex items-start gap-2.5 text-p-base text-ink-gray-6">
					<span class="lucide-share mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
						__("On an iPhone, tap Share, then Add to Home Screen. The app then opens like any other and keeps working with no signal.")
					}}
				</p>
				<Button
					size="lg"
					variant="solid"
					class="mt-5 min-h-[52px] w-full text-xl-medium"
					:label="startLabel"
					:disabled="!canStart"
					:loading="isSaving"
					@click="start()"
				/>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
import { Button, TextInput } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { NOT_A_FIRST_NAME, type Tone, addFriend, friends, isMinorMember } from "@/data/friends";
import { setSettings } from "@/data/member";
import { __ } from "@/data/translate";
import Face from "@/parts/Face.vue";
import Mark from "@/parts/Mark.vue";
import { showError } from "@/ui";

const TONES: Tone[] = ["amber", "green", "blue", "violet", "red"];
const FADES = ["", "opacity-60", "opacity-30"];
const router = useRouter();
const name = ref("");
const hint = ref("");
const isSaving = ref(false);
const names = reactive<string[]>([]);
/** An iPhone keeps the app's saved items and works offline only from the Home Screen. */
const isIphone =
	(/iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)) &&
	!window.matchMedia("(display-mode: standalone)").matches;

const canStart = computed(() => names.length > 0 || friends.length > 0);
const startLabel = computed(() => {
	if (!names.length) return __("Start");
	return names.length === 1 ? __("Pray for {0} now", [names[0]]) : __("Pray for them now");
});

function add(): void {
	const firstName = name.value.trim();
	hint.value = NOT_A_FIRST_NAME.test(firstName) ? __("Write only a first name, with no email address or number.") : "";
	if (hint.value) return;
	if (firstName && !names.includes(firstName)) names.push(firstName);
	name.value = "";
}

async function start(): Promise<void> {
	isSaving.value = true;
	try {
		await setSettings({ has_started: true });
		// Each saved name leaves the list, so a second try after an error adds no one twice.
		while (names.length) {
			await addFriend(names[0], "");
			names.shift();
		}
		await router.push("/");
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}
</script>
