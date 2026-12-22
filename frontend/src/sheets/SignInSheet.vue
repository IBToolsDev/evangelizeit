<template>
	<!-- The sign-in ended: sign in again here and stay on the same screen. -->
	<FormSheet :open="sheet.open === 'signin'" :title="title" size="sm" @close="closeSheet()">
		<p class="text-p-lg text-ink-gray-7">
			{{ __("Your sign-in ended. Nothing is lost: what you saved waits on this phone until you sign in again.") }}
		</p>
		<form id="sign-in" class="mt-5 grid gap-4" @submit.prevent="submit()">
			<TextInput v-model="user" size="lg" :label="__('Email')" autocomplete="username" required />
			<!-- Not Frappe UI's Password: its show button is 20 px wide and its label is not translated. -->
			<TextInput
				v-model="password"
				:type="isPasswordShown ? 'text' : 'password'"
				size="lg"
				class="[&_input]:pe-12"
				:label="__('Password')"
				autocomplete="current-password"
				required
			>
				<template #suffix>
					<button
						type="button"
						class="-me-3 flex h-full min-h-10 w-11 items-center justify-center rounded-5 text-ink-gray-6 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
						:aria-label="__('Show password')"
						:aria-pressed="isPasswordShown"
						@click="isPasswordShown = !isPasswordShown"
					>
						<span :class="isPasswordShown ? 'lucide-eye-off' : 'lucide-eye'" class="size-5" aria-hidden="true" />
					</button>
				</template>
			</TextInput>
			<ErrorMessage :message="error" />
		</form>
		<a :href="getSignInPageUrl()" class="mt-3 inline-flex min-h-11 items-center text-base-medium text-ink-gray-7 underline decoration-outline-gray-3 underline-offset-4">{{ __("Other ways to sign in") }}</a>
		<template #actions>
			<Button
				type="submit"
				form="sign-in"
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="__('Sign in')"
				:loading="isSigningIn"
				:disabled="!user.trim() || !password"
			/>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, ErrorMessage, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { unsentCount } from "@/data/outbox";
import { getSignInError, getSignInPageUrl, signIn } from "@/data/session";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet } from "@/ui";

const user = ref("");
const password = ref("");
const isPasswordShown = ref(false);
const error = ref("");
const isSigningIn = ref(false);
const title = computed(() => {
	const count = unsentCount.value;
	if (!count) return __("Sign in again");
	return count === 1 ? __("Sign in to send 1 saved item") : __("Sign in to send {0} saved items", [count]);
});

watch(
	() => sheet.open,
	(open) => {
		if (open !== "signin") return;
		user.value = boot.user.name;
		password.value = "";
		isPasswordShown.value = false;
		error.value = "";
	},
);

async function submit(): Promise<void> {
	isSigningIn.value = true;
	error.value = "";
	try {
		await signIn(user.value.trim(), password.value);
		closeSheet();
	} catch (failure) {
		error.value = getSignInError(failure);
	} finally {
		isSigningIn.value = false;
		password.value = "";
	}
}
</script>
