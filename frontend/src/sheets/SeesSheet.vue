<template>
	<FormSheet :open="sheet.open === 'sees'" :title="__('What your church can see')" size="sm" @close="closeSheet()">
		<h3 class="text-lg-semibold text-ink-gray-9">{{ __("Your church can see") }}</h3>
		<ul class="mt-2 grid gap-2.5 text-p-lg text-ink-gray-8">
			<li v-for="line in CAN" :key="line" class="flex gap-3">
				<span class="lucide-check mt-1 size-4 shrink-0 text-ink-gray-7" aria-hidden="true" />{{ line }}
			</li>
		</ul>
		<h3 class="mt-6 text-lg-semibold text-ink-gray-9">{{ __("It cannot see") }}</h3>
		<ul class="mt-2 grid gap-2.5 text-p-lg text-ink-gray-8">
			<li v-for="line in CANNOT" :key="line" class="flex gap-3">
				<span class="lucide-x mt-1 size-4 shrink-0 text-ink-gray-7" aria-hidden="true" />{{ line }}
			</li>
		</ul>
		<p class="mt-6 text-p-base text-ink-gray-6">
			{{ __("When you remove someone, the app keeps no copy. Signing out other devices stops them from sending or getting anything new, but a phone keeps the first names it already has until its data is cleared.") }}
		</p>
		<p class="mt-3 text-p-base text-ink-gray-6">
			{{ __("A System Manager of this site and the people who run the server can still reach every record, and backups keep copies until they expire.") }}
		</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet } from "@/ui";

const CAN = [
	__("Totals for the whole church, when a number is 5 or more"),
	__("People you asked them to help, after the person said yes"),
	__("Doors marked do not visit, and visits on your team's streets"),
];
const CANNOT = [__("Your list, your notes or your next steps"), __("Who you pray for, or when"), __("Which pages you sent, and to whom")];
</script>
