<template>
	<FormSheet :open="sheet.open === 'share'" :title="page ? __('Share {0}', [page.title]) : __('Share a page')" size="sm" @close="closeSheet()">
		<template v-if="!sheet.page">
			<p class="text-lg-medium text-ink-gray-7">{{ __("Which page?") }}</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<Chip v-for="item in gospelPages" :key="item.name" :pressed="page?.name === item.name" @click="chosen = item.name">{{ item.title }}</Chip>
			</div>
		</template>
		<ul class="grid gap-2" :class="sheet.page ? '' : 'mt-5'">
			<li v-for="row in rows" :key="row.key">
				<button class="flex min-h-16 w-full items-center gap-4 rounded-6 bg-surface-gray-2 px-4 py-2.5 text-start hover:bg-surface-gray-3" @click="run(row.key)">
					<span :class="row.icon" class="size-6 shrink-0 text-ink-gray-8" aria-hidden="true" />
					<span class="min-w-0 flex-1">
						<span class="block text-xl-medium text-ink-gray-9">{{ row.label }}</span>
						<span class="block text-lg text-ink-gray-7 lg:text-base">{{ row.summary }}</span>
					</span>
				</button>
			</li>
		</ul>
		<div v-if="boot.is_leader" class="mt-4">
			<Switch v-model="isChurchLink" :label="__('Use the church link')" :description="__('Replies go to the follow-up team, not to you.')" />
		</div>
		<p class="mt-4 text-p-base text-ink-gray-6">{{ note }}</p>
		<Button
			v-if="!isChurchLink"
			size="lg"
			variant="ghost"
			class="-ms-2 mt-1 min-h-11"
			icon-left="lucide-refresh-cw"
			:label="__('Make a new link')"
			@click="makeNewLink()"
		/>
	</FormSheet>
	<FormSheet :open="sheet.open === 'qr'" :title="qr?.title" size="sm" @close="closeSheet()">
		<div v-if="qr" class="mx-auto max-w-72"><Qr :text="qr.url" :label="qr.title" /></div>
		<p class="mt-4 text-center text-p-lg text-ink-gray-7">{{ __("Ask your friend to point a camera here. It opens with no app and no login.") }}</p>
		<p v-if="qr" class="mt-2 select-all break-all text-center text-base text-ink-gray-6">{{ qr.url }}</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, Switch, dialog, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { isMinorMember } from "@/data/friends";
import { addLog } from "@/data/logs";
import { isSafeMode, newShareKey } from "@/data/member";
import { church, getPrintLink, getShareLink, gospelPages, isBook } from "@/data/pages";
import { getConsentLink } from "@/data/replies";
import { __ } from "@/data/translate";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import Qr from "@/parts/Qr.vue";
import { copyLink, sendLink } from "@/share";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

type Action = "send" | "copy" | "qr" | "cards" | "pamphlet" | "order";

const chosen = ref("");
const isChurchLink = ref(false);
const page = computed(() => sheet.page ?? gospelPages.find((item) => item.name === chosen.value) ?? gospelPages[0]);
const rows = computed(() => {
	const all: { key: Action; label: string; summary: string; icon: string }[] = [
		{ key: "send", label: __("Send with my phone"), summary: __("Text, email or any chat app"), icon: "lucide-send" },
		{ key: "copy", label: __("Copy the link"), summary: __("To paste it anywhere"), icon: "lucide-link" },
		{ key: "qr", label: __("Show QR code"), summary: __("Your friend scans it with a camera"), icon: "lucide-qr-code" },
		{ key: "cards", label: __("Print cards"), summary: __("Eight cards on one sheet, with the QR code"), icon: "lucide-printer" },
	];
	if (page.value && !isBook(page.value)) {
		all.push({ key: "pamphlet", label: __("Print a pamphlet"), summary: __("The whole text to fold, with the QR code on the back"), icon: "lucide-book-open" });
	}
	if (page.value?.order_url) {
		all.push({ key: "order", label: __("Order printed copies"), summary: __("Opens another website"), icon: "lucide-external-link" });
	}
	return all;
});
const note = computed(() => {
	const seen = isMinorMember.value
		? __("Your church leaders answer the replies to your link. The app does not record who opens it.")
		: __("You see the replies to your link. The app does not record who opens it.");
	if (isChurchLink.value) return __("The page shows {0} and no name of a member.", [church.name]);
	if (isSafeMode.value || !boot.member.name_on_links) return `${__("The page does not show your name.")} ${seen}`;
	return `${__("The page shows your first name.")} ${seen}`;
});
/** The QR code shows a page link, or the link on which a friend says yes to the church ("Ask the church to help"). */
const qr = computed(() => {
	if (sheet.kind === "yes" && sheet.friend) {
		return { title: __("For {0} to say yes", [sheet.friend.first_name]), url: getConsentLink(sheet.friend) };
	}
	return page.value ? { title: page.value.title, url: getShareLink(page.value.name, isChurchLink.value) } : null;
});

watch(
	() => sheet.open,
	(open) => {
		if (open !== "share") return;
		chosen.value = boot.settings.default_page;
		isChurchLink.value = false;
	},
);

async function run(key: Action): Promise<void> {
	const friend = sheet.friend;
	const shared = page.value;
	if (!shared) return;
	const link = getShareLink(shared.name, isChurchLink.value);
	if (key === "qr") return openSheet("qr", { page: shared, friend });
	closeSheet();
	if (key === "order") return openTab(shared.order_url ?? "");
	if (key === "cards") return openTab(getPrintLink(shared.name, "Eit QR Cards", isChurchLink.value));
	if (key === "pamphlet") return openTab(getPrintLink(shared.name, "Eit Pamphlet", isChurchLink.value));

	const result = key === "copy" ? ((await copyLink(link)) ? "sent" : "failed") : await sendLink(shared.title, link);
	if (result === "failed") openSheet("qr", { page: shared, friend });
	if (result !== "sent" || !friend) return;
	try {
		showSaved(await addLog("Sent a page", friend.name, "", shared.title, shared.name));
	} catch (error) {
		showError(error);
	}
}

function openTab(url: string): void {
	window.open(url, "_blank", "noopener");
}

function makeNewLink(): void {
	dialog.confirm({
		title: __("Make a new link?"),
		message: __("Your old links and printed cards still open the page, but their replies go to the follow-up team and no longer to you."),
		confirmLabel: __("Make a new link"),
		onConfirm: async () => {
			try {
				await newShareKey();
				toast.success(__("Your links are new. Share them again."));
			} catch (error) {
				showError(error);
			}
		},
	});
}
</script>
