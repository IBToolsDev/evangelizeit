<template>
	<!-- The friend answers on the member's phone. The words are the same as on the guest page (sharing.py). -->
	<form v-if="!sentTo" class="my-auto py-4" novalidate @submit.prevent="send()">
		<p class="mb-4 flex items-start gap-2 rounded-6 bg-surface-gray-2 px-3.5 py-2.5 text-p-base text-ink-gray-7">
			<span class="lucide-smartphone mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
				__("Hand the phone to your friend for this part. The answer goes to you and your church.")
			}}
		</p>
		<h2 class="text-balance text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ words.ask }}</h2>
		<p class="mt-1 text-lg text-ink-gray-6">{{ words.hint }}</p>
		<ul class="mt-5 space-y-2.5">
			<li v-for="(icon, key) in ICONS" :key="key">
				<button
					type="button"
					class="flex min-h-16 w-full items-center gap-4 rounded-7 px-4 text-start text-xl-medium"
					:class="picked.includes(key) ? 'bg-accent-wash text-ink-gray-9 ring-2 ring-accent' : 'bg-surface-gray-2 text-ink-gray-8'"
					:aria-pressed="picked.includes(key)"
					@click="toggle(key)"
				>
					<span :class="icon" class="size-6 shrink-0 text-accent" aria-hidden="true" /><span class="flex-1">{{ words.options[key] }}</span>
					<span v-if="picked.includes(key)" class="lucide-check size-5 text-accent-ink" aria-hidden="true" />
				</button>
			</li>
		</ul>
		<div v-if="picked.length" class="mt-6 grid gap-3">
			<TextInput v-model="firstName" size="lg" :label="words.name" :maxlength="40" required />
			<UnderAge v-model="isMinor" :label="words.minor" class="-my-2" />
			<p v-if="isMinor" class="flex items-start gap-2 rounded-6 bg-surface-gray-2 px-3.5 py-2.5 text-p-base text-ink-gray-7" role="alert">
				<span class="lucide-triangle-alert mt-0.5 size-4 shrink-0 text-ink-amber-5" aria-hidden="true" />{{ words.minor_hint }}
			</p>
			<TextInput
				v-model="contact"
				size="lg"
				:label="words.contact"
				:description="needsContact ? words.contact_hint : ''"
				:maxlength="140"
				:required="needsContact"
			/>
			<TextInput
				v-if="picked.includes('visit')"
				v-model="address"
				size="lg"
				:label="words.address"
				:description="words.address_hint"
				:maxlength="300"
			/>
			<Textarea v-model="message" size="lg" :rows="2" :maxlength="1000" :label="words.message" />
			<Checkbox v-if="contact.trim() && !isMinor" v-model="churchNews" size="md" :label="words.news" />
			<p class="text-p-base text-ink-gray-6">{{ words.consent }} {{ contact.trim() ? words.will_contact : "" }}</p>
			<p v-if="problem" class="text-p-base text-ink-red-7" role="alert">{{ problem }}</p>
			<Button
				type="submit"
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="words.send"
				:loading="isSending"
				:disabled="!canSend"
			/>
		</div>
	</form>
	<div v-else class="my-auto py-4" role="status">
		<span class="flex size-14 items-center justify-center rounded-full bg-accent text-white"><span class="lucide-check size-7" aria-hidden="true" /></span>
		<h2 class="mt-5 text-[1.9rem] font-semibold leading-tight tracking-tight text-ink-gray-9">{{ words.thanks_to.replace("{0}", sentTo) }}</h2>
		<p class="mt-3 text-p-2xl text-ink-gray-6">{{ words.after }}</p>
		<template v-if="hasReading">
			<p class="mt-3 text-p-xl text-ink-gray-6">{{ words.read_hint }}</p>
			<Button
				size="lg"
				variant="outline"
				class="mt-6 min-h-12 px-5 text-lg-medium"
				icon-left="lucide-book-open"
				:label="words.read"
				@click="router.push(`/share/${FIRST_READING}`)"
			/>
		</template>
		<div class="mt-8 rounded-7 bg-surface-gray-2 px-4 py-3.5">
			<p class="text-p-base text-ink-gray-7">{{ words.keep_shown }}</p>
		</div>
	</div>
</template>

<script setup lang="ts">
import { Button, Checkbox, TextInput, Textarea } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";

import { ApiError } from "@/data/api";
import { FIRST_READING, type PresentWords, getPage } from "@/data/pages";
import { type Want, addReply } from "@/data/replies";
import { __ } from "@/data/translate";
import UnderAge from "@/parts/UnderAge.vue";
import { isContact } from "@/share";

type Answer = Exclude<Want, "contact">;

const props = defineProps<{ page: string; language: string; words: PresentWords }>();

const router = useRouter();
const ICONS: Record<Answer, string> = {
	trusted: "lucide-sparkles",
	question: "lucide-circle-help",
	pray: "lucide-heart",
	visit: "lucide-house",
};

const picked = ref<Answer[]>([]);
const firstName = ref("");
const contact = ref("");
const address = ref("");
const message = ref("");
const isMinor = ref(false);
const churchNews = ref(false);
const isSending = ref(false);
/** Why the answer was not sent. It shows in the form, because a toast would cover Send. */
const problem = ref("");
/** The first name on the thank-you screen, once the answer is kept. */
const sentTo = ref("");

const hasReading = computed(() => props.page !== FIRST_READING && Boolean(getPage(FIRST_READING)));
const wantsVisit = computed(() => picked.value.includes("visit"));
const needsContact = computed(() => picked.value.includes("question") || wantsVisit.value);
const canSend = computed(() => Boolean(firstName.value.trim()) && (!needsContact.value || Boolean(contact.value.trim())));

watch(contact, () => (problem.value = ""));

function toggle(key: Answer): void {
	picked.value = picked.value.includes(key) ? picked.value.filter((value) => value !== key) : [...picked.value, key];
}

async function send(): Promise<void> {
	if (!canSend.value || isSending.value) return;
	const name = firstName.value.trim();
	const reach = contact.value.trim();
	problem.value = reach && !isContact(reach) ? props.words.check_contact : "";
	if (problem.value) return;
	isSending.value = true;
	try {
		await addReply({
			page: props.page,
			language: props.language,
			first_name: name,
			wants: [...picked.value],
			contact: reach,
			address: wantsVisit.value ? address.value.trim() : "",
			message: message.value.trim(),
			is_adult: !isMinor.value,
			church_news: Boolean(reach) && !isMinor.value && churchNews.value,
			consent_wording: props.words.consent_wording,
		});
		sentTo.value = name;
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		problem.value = error.message;
	} finally {
		isSending.value = false;
	}
}
</script>
