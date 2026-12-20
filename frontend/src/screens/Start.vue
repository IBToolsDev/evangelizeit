<template>
	<!-- The first minute: a few first names, then straight to prayer. -->
	<div class="fixed inset-0 flex flex-col overflow-y-auto bg-surface-base">
		<div
			class="mx-auto flex w-full max-w-[30rem] flex-1 flex-col px-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-[max(2.5rem,env(safe-area-inset-top))]"
		>
			<Mark class="size-14" />
			<h1 class="mt-7 text-balance text-[2.1rem] font-semibold leading-[1.1] tracking-tight text-ink-gray-9">{{ __("Who are you praying for?") }}</h1>
			<p class="mt-3 text-p-xl text-ink-gray-6">{{ __("Start with the people God has put near you. A first name is enough.") }}</p>
			<form class="mt-7 flex gap-2" @submit.prevent="add()">
				<TextInput v-model="name" size="lg" class="tall flex-1" :placeholder="__('First name')" :aria-label="__('First name')" />
				<Button type="submit" size="lg" variant="subtle" class="min-h-12 px-5 text-lg-medium" :label="__('Add')" :disabled="!name.trim()" />
			</form>
			<ul class="mt-5 space-y-1">
				<li v-for="(firstName, index) in names" :key="firstName" class="flex min-h-14 items-center gap-3.5">
					<Face :name="firstName" :tone="TONES[index % TONES.length]" :size="42" />
					<span class="flex-1 text-xl-medium text-ink-gray-9">{{ firstName }}</span>
					<button class="flex size-11 items-center justify-center text-ink-gray-6" :aria-label="__('Remove {0}', [firstName])" @click="names.splice(index, 1)">
						<span class="lucide-x size-5" aria-hidden="true" />
					</button>
				</li>
			</ul>
			<div class="mt-auto pt-8">
				<template v-if="askAge">
					<Checkbox v-model="isAdult" size="md" :label="__('I am 18 or older')" />
					<p class="mt-4 flex items-start gap-2.5 text-p-lg text-ink-gray-6">
						<span :class="isAdult ? 'lucide-lock' : 'lucide-smartphone'" class="mt-1 size-4 shrink-0" aria-hidden="true" />{{
							isAdult ? __("Private to you. Church leaders cannot open it in the app.") : __("Under 18, your list stays on this phone only.")
						}}
					</p>
				</template>
				<Button
					size="lg"
					variant="solid"
					class="mt-5 min-h-[52px] w-full text-xl-medium"
					:label="startLabel"
					:disabled="!names.length"
					:loading="isSaving"
					@click="start()"
				/>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { Button, Checkbox, TextInput } from "frappe-ui";
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { type Tone, addFriend } from "@/data/friends";
import { setAge } from "@/data/member";
import { __ } from "@/data/translate";
import Face from "@/parts/Face.vue";
import Mark from "@/parts/Mark.vue";
import { showError } from "@/ui";

const TONES: Tone[] = ["amber", "green", "blue", "violet", "red"];
const router = useRouter();
const name = ref("");
const isAdult = ref(false);
const isSaving = ref(false);
const names = reactive<string[]>([]);
/** The people provider may know the member's age already. */
const askAge = boot.member.age === null;

const startLabel = computed(() => {
	if (!names.length) return __("Start");
	return names.length === 1 ? __("Pray for {0} now", [names[0]]) : __("Pray for them now");
});

function add(): void {
	const firstName = name.value.trim();
	if (firstName && !names.includes(firstName)) names.push(firstName);
	name.value = "";
}

async function start(): Promise<void> {
	isSaving.value = true;
	try {
		if (askAge) await setAge(isAdult.value);
		for (const firstName of names) await addFriend(firstName, "", false);
		await router.push("/");
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}
</script>
