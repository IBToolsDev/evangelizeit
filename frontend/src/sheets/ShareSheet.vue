<template>
	<FormSheet :open="sheet.open === 'share'" :title="page ? __('Share {0}', [page.title]) : __('Share a page')" size="sm" @close="closeSheet()">
		<template v-if="!sheet.page">
			<p class="text-lg-medium text-ink-gray-7">{{ __("Which page?") }}</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<Chip v-for="item in gospelPages" :key="item.name" :pressed="chosen === item.name" @click="chosen = item.name">{{ item.title }}</Chip>
			</div>
		</template>
		<ul class="grid gap-2" :class="sheet.page ? '' : 'mt-5'">
			<li v-for="row in ROWS" :key="row.key">
				<button class="flex min-h-16 w-full items-center gap-4 rounded-6 bg-surface-gray-2 px-4 text-start hover:bg-surface-gray-3" @click="run(row.key)">
					<span :class="row.icon" class="size-6 shrink-0 text-ink-gray-8" aria-hidden="true" />
					<span class="min-w-0 flex-1">
						<span class="block text-xl-medium text-ink-gray-9">{{ row.label }}</span>
						<span class="block text-lg text-ink-gray-6 lg:text-base">{{ row.summary }}</span>
					</span>
				</button>
			</li>
		</ul>
		<p class="mt-4 text-p-base text-ink-gray-6">
			{{ __("The page shows your first name and your church. You see the replies to your link. The app does not record who opens it.") }}
		</p>
	</FormSheet>
	<FormSheet :open="sheet.open === 'qr'" :title="qr?.title" size="sm" @close="closeSheet()">
		<div v-if="qr" class="mx-auto max-w-72"><Qr :text="qr.url" :label="qr.title" /></div>
		<p class="mt-4 text-center text-p-lg text-ink-gray-7">{{ __("Ask your friend to point a camera here. It opens with no app and no login.") }}</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { toast } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { addLog } from "@/data/logs";
import { getShareLink, gospelPages } from "@/data/pages";
import { getConsentLink } from "@/data/replies";
import { __ } from "@/data/translate";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import Qr from "@/parts/Qr.vue";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

const ROWS = [
	{ key: "send", label: __("Send with my phone"), summary: __("Text, email or any chat app"), icon: "lucide-send" },
	{ key: "qr", label: __("Show QR code"), summary: __("Your friend scans it with a camera"), icon: "lucide-qr-code" },
	{ key: "print", label: __("Print cards"), summary: __("Ten cards on one page, with your QR code"), icon: "lucide-printer" },
];

const chosen = ref(boot.settings.default_page);
const page = computed(() => sheet.page ?? gospelPages.find((item) => item.name === chosen.value) ?? gospelPages[0]);
/** The QR code shows a page link, or the link on which a friend says yes to the church ("Ask the church to help"). */
const qr = computed(() => {
	if (sheet.kind === "yes" && sheet.friend) {
		return { title: __("For {0} to say yes", [sheet.friend.first_name]), url: getConsentLink(sheet.friend) };
	}
	return page.value ? { title: page.value.title, url: getShareLink(page.value.name) } : null;
});

watch(
	() => sheet.open,
	(open) => open === "share" && (chosen.value = boot.settings.default_page),
);

async function run(key: string): Promise<void> {
	const friend = sheet.friend;
	const shared = page.value;
	if (!shared) return;
	if (key === "qr") return openSheet("qr", { page: shared, friend });
	closeSheet();
	if (key === "print") {
		toast.success(__("A sheet of ten cards is ready to print"));
		return;
	}
	const result = await sendLink(shared.title, getShareLink(shared.name));
	if (result === "failed") openSheet("qr", { page: shared, friend });
	if (result !== "sent" || !friend) return;
	try {
		showSaved(await addLog("Sent a page", friend.name, "", shared.title));
	} catch (error) {
		showError(error);
	}
}

/** The phone's own share sheet, else the clipboard. With neither, the QR code shows instead. */
async function sendLink(title: string, url: string): Promise<"sent" | "cancelled" | "failed"> {
	if (navigator.share) {
		try {
			await navigator.share({ title, url });
			return "sent";
		} catch (error) {
			if (error instanceof DOMException && error.name === "AbortError") return "cancelled";
		}
	}
	try {
		await navigator.clipboard.writeText(url);
	} catch {
		return "failed";
	}
	toast.success(__("The link is copied"));
	return "sent";
}
</script>
