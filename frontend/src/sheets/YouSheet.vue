<template>
	<FormSheet :open="sheet.open === 'you'" :title="boot.user.full_name" size="sm" @close="closeSheet()">
		<template v-if="boot.is_leader">
			<p class="text-base-medium text-ink-gray-6">{{ __("For leaders") }}</p>
			<ul class="mt-1 divide-y divide-outline-gray-1">
				<li>
					<button class="flex min-h-14 w-full items-center gap-4 px-2 text-start text-lg text-ink-gray-8" @click="go('/follow-up')">
						<span class="lucide-message-circle-reply size-5 text-ink-gray-6" aria-hidden="true" /><span class="flex-1">{{ __("Follow-up") }}</span>
						<span v-if="waitingCount" class="text-lg text-accent-ink">{{ __("{0} waiting", [waitingCount]) }}</span>
						<span v-else class="lucide-chevron-right size-5 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
					</button>
				</li>
				<li>
					<button class="flex min-h-14 w-full items-center gap-4 px-2 text-start text-lg text-ink-gray-8" @click="go('/numbers')">
						<span class="lucide-chart-no-axes-column size-5 text-ink-gray-6" aria-hidden="true" /><span class="flex-1">{{ __("Numbers") }}</span>
						<span class="lucide-chevron-right size-5 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
					</button>
				</li>
			</ul>
			<p class="mt-5 text-base-medium text-ink-gray-6">{{ __("You") }}</p>
		</template>
		<p v-if="isMinorMember" class="px-2 pb-2 pt-1 text-p-base text-ink-gray-6">
			{{ __("Your church says that you are under {0}. The church office can change that.", [boot.member.adult_age]) }}
		</p>
		<div class="mt-1 grid gap-1">
			<Switch
				:model-value="boot.member.reminders_on"
				class="you-row"
				size="md"
				padded
				icon="lucide-bell"
				:label="__('Prayer reminder')"
				:description="boot.member.reminders_on ? __('Every day at {0}, by email', [reminderTime]) : __('Off')"
				@update:model-value="(value: boolean) => save({ reminders_on: value })"
			/>
			<div v-if="boot.member.reminders_on" class="flex min-h-12 items-center gap-4 pe-2 ps-11">
				<span class="flex-1 text-lg text-ink-gray-7">{{ __("Time") }}</span>
				<TimePicker
					:model-value="reminderTime"
					class="w-32"
					size="lg"
					:interval="60"
					:typeable="false"
					:aria-label="__('Reminder time')"
					@update:model-value="(value: string) => save({ reminder_hour: Number(value.slice(0, 2)) })"
				/>
			</div>
			<div class="flex min-h-14 items-center gap-4 px-2">
				<span class="lucide-users-round size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<span class="flex-1 text-lg text-ink-gray-8">{{ __("People each day") }}</span>
				<Select
					:model-value="String(boot.member.people_per_day)"
					class="w-32"
					size="lg"
					:options="PER_DAY"
					:aria-label="__('People each day')"
					@update:model-value="(value) => save({ people_per_day: Number(value) })"
				/>
			</div>
			<div class="flex min-h-14 items-center gap-4 px-2">
				<span class="lucide-sun-moon size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<span class="flex-1 text-lg text-ink-gray-8">{{ __("Appearance") }}</span>
				<Select :model-value="colorScheme" class="w-32" size="lg" :options="SCHEMES" :aria-label="__('Appearance')" @update:model-value="(value) => setColorScheme(value as ColorScheme)" />
			</div>
			<Switch
				:model-value="isSafeMode"
				class="you-row"
				size="md"
				padded
				icon="lucide-eye-off"
				:disabled="boot.settings.safe_mode_for_everyone || (isMinorMember && !isSafeMode)"
				:label="__('Keep nothing on this phone')"
				:description="safeModeText"
				@update:model-value="(value: boolean) => changeSafeMode(value)"
			/>
			<Switch
				:model-value="boot.member.name_on_links && !isSafeMode"
				class="you-row"
				size="md"
				padded
				icon="lucide-id-card"
				:disabled="isSafeMode"
				:label="__('Show my first name on my links')"
				:description="boot.user.first_name ? __('“Shared by {0}” under a page you send', [boot.user.first_name]) : __('Your account has no first name yet')"
				@update:model-value="(value: boolean) => save({ name_on_links: value })"
			/>
		</div>

		<ConnectionsList />

		<section v-if="unsentCount || refusedItems.length || otherUsersItems.length" class="mt-5" :aria-label="__('Saved on this phone')">
			<p class="text-base-medium text-ink-gray-6">{{ __("Saved on this phone") }}</p>
			<div v-if="unsentCount" class="mt-1 flex min-h-14 items-center gap-4 px-2">
				<span class="lucide-cloud-upload size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<span class="flex-1 text-lg text-ink-gray-8">{{
					unsentCount === 1 ? __("1 entry waits to send") : __("{0} entries wait to send", [unsentCount])
				}}</span>
				<Button size="lg" variant="subtle" class="min-h-11" :label="__('Send now')" :loading="isSending" :disabled="isOffline" @click="replay()" />
			</div>
			<ul v-if="refusedItems.length" class="mt-1 divide-y divide-outline-gray-1">
				<li v-for="item in refusedItems" :key="item.id" class="py-3">
					<p class="text-lg-medium text-ink-gray-9">{{ item.label }}</p>
					<p class="mt-0.5 text-p-base text-ink-red-7">{{ item.refused }}</p>
					<div class="mt-2 flex gap-2">
						<Button size="lg" variant="subtle" class="min-h-11" :label="__('Try again')" @click="retry(item)" />
						<Button size="lg" variant="ghost" class="min-h-11" :label="__('Discard')" @click="discard(item)" />
					</div>
				</li>
			</ul>
			<div v-if="otherUsersItems.length" class="mt-1 flex min-h-14 items-center gap-4 px-2">
				<span class="lucide-user-x size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<span class="flex-1 text-lg text-ink-gray-8">{{
					otherUsersItems.length === 1
						? __("1 entry saved by another user")
						: __("{0} entries saved by another user", [otherUsersItems.length])
				}}</span>
				<Button size="lg" variant="ghost" class="min-h-11" :label="__('Discard')" @click="discardOthers()" />
			</div>
		</section>

		<ul class="mt-2 divide-y divide-outline-gray-1 border-t border-outline-gray-1">
			<li v-for="row in rows" :key="row.label">
				<button class="flex min-h-14 w-full items-center gap-4 px-2 text-start text-lg text-ink-gray-8" @click="row.run()">
					<span :class="row.icon" class="size-5 text-ink-gray-6" aria-hidden="true" /><span class="flex-1">{{ row.label }}</span>
					<span v-if="row.isMore" class="lucide-chevron-right size-5 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
				</button>
			</li>
		</ul>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, type ColorScheme, Select, Switch, TimePicker, dialog, toast, useColorScheme } from "frappe-ui";
import { computed } from "vue";
import { useRouter } from "vue-router";

import { isOffline } from "@/data/api";
import { boot } from "@/data/boot";
import { countLostBySafeMode, deleteList, getListFile, isMinorMember, turnOnSafeMode } from "@/data/friends";
import { type EditableSettings, isSafeMode, setSettings, signOutOtherDevices } from "@/data/member";
import { discard, isSending, otherUsersItems, refusedItems, replay, retry, unsentCount } from "@/data/outbox";
import { phoneFriends } from "@/data/phone";
import { waitingCount } from "@/data/replies";
import { signOut } from "@/data/session";
import { __ } from "@/data/translate";
import { sendHeldTaps } from "@/data/visits";
import ConnectionsList from "@/parts/ConnectionsList.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, openSheet, sheet, showError } from "@/ui";

const router = useRouter();
const { colorScheme, setColorScheme } = useColorScheme();
const PER_DAY = ["3", "5"].map((value) => ({ label: value, value }));
const SCHEMES = [
	{ label: __("Light"), value: "light" },
	{ label: __("Dark"), value: "dark" },
	{ label: __("System"), value: "system" },
];
const reminderTime = computed(() => `${String(boot.member.reminder_hour).padStart(2, "0")}:00`);
const safeModeText = computed(() => {
	if (boot.settings.safe_mode_for_everyone) return __("Your church turned this on for everyone.");
	if (isMinorMember.value && !isSafeMode.value) return __("Under {0}, your list is only on this phone, so this stays off.", [boot.member.adult_age]);
	return __("Lists load and save only with a signal. Links do not show your name.");
});

const rows = computed(() => [
	{ label: __("What your church can see"), icon: "lucide-shield-check", isMore: true, run: () => openSheet("sees") },
	{ label: __("Download my list"), icon: "lucide-download", isMore: false, run: () => download() },
	{ label: __("Delete my list"), icon: "lucide-trash-2", isMore: false, run: () => confirmDelete() },
	{ label: __("Sign out other devices"), icon: "lucide-smartphone", isMore: false, run: () => endOtherSessions() },
	{ label: __("Sign out"), icon: "lucide-log-out", isMore: false, run: () => confirmSignOut() },
]);

async function save(values: Partial<EditableSettings>): Promise<void> {
	try {
		await setSettings(values);
	} catch (error) {
		showError(error);
	}
}

/** Turning safe mode on deletes what has nowhere else to go, so the member confirms when something does. */
function changeSafeMode(value: boolean): void {
	if (!value) {
		save({ safe_mode: false });
		return;
	}
	const lost = countLostBySafeMode();
	const turnOn = () => turnOnSafeMode().catch(showError);
	if (!lost) {
		turnOn();
		return;
	}
	dialog.danger({
		title: __("Keep nothing on this phone?"),
		message:
			lost === 1
				? __("1 entry is only on this phone. Turning this on deletes it.")
				: __("{0} entries are only on this phone. Turning this on deletes them.", [lost]),
		confirmLabel: __("Delete and turn on"),
		onConfirm: turnOn,
	});
}

async function download(): Promise<void> {
	try {
		const link = document.createElement("a");
		link.href = URL.createObjectURL(await getListFile());
		link.download = "my-list.csv";
		link.click();
		setTimeout(() => URL.revokeObjectURL(link.href), 1000);
	} catch (error) {
		showError(error);
	}
}

function confirmDelete(): void {
	dialog.danger({
		title: __("Delete my list?"),
		message: __("Every person on your list and everything you wrote is deleted for good. It cannot be undone."),
		confirmLabel: __("Delete"),
		onConfirm: async () => {
			try {
				await deleteList();
				toast.success(__("Your list is gone"));
			} catch (error) {
				showError(error);
			}
		},
	});
}

function go(path: string): void {
	closeSheet();
	router.push(path);
}

async function discardOthers(): Promise<void> {
	for (const item of otherUsersItems.value) await discard(item);
}

async function endOtherSessions(): Promise<void> {
	try {
		await signOutOtherDevices();
		toast.success(__("Your other phones and computers are signed out"));
	} catch (error) {
		showError(error);
	}
}

/** Signing out deletes what is only on this phone, so the member confirms when something has not gone yet. */
async function confirmSignOut(): Promise<void> {
	await sendHeldTaps();
	const count = unsentCount.value + refusedItems.value.length + phoneFriends.value.length;
	if (!count) {
		signOut().catch(showError);
		return;
	}
	dialog.danger({
		title: __("Sign out?"),
		message:
			count === 1
				? __("1 entry is only on this phone. Signing out deletes it.")
				: __("{0} entries are only on this phone. Signing out deletes them.", [count]),
		confirmLabel: __("Sign out"),
		onConfirm: () => signOut().catch(showError),
	});
}
</script>
