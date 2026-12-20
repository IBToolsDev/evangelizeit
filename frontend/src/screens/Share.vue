<template>
	<PageTop :title="__('Share')" />
	<div class="mx-auto w-full max-w-[40rem] pb-12 pt-4 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<section aria-labelledby="present-title">
			<div class="px-5 lg:px-0">
				<h2 id="present-title" class="text-xl-semibold text-ink-gray-9">{{ __("Present or send") }}</h2>
			</div>
			<div class="snap-row mt-3 flex gap-3.5 px-5 lg:grid lg:grid-cols-4 lg:gap-4 lg:px-0" style="scroll-padding-inline: 1.25rem">
				<article
					v-for="page in gospelPages"
					:key="page.name"
					class="flex w-[78%] shrink-0 flex-col overflow-hidden rounded-8 bg-surface-gray-2 sm:w-[46%] lg:w-auto"
				>
					<RouterLink :to="`/share/${page.name}`" class="block aspect-[16/10] w-full" :aria-label="__('Present {0}', [page.title])">
						<Cover :kind="page.cover" />
					</RouterLink>
					<div class="flex flex-1 flex-col p-4">
						<h3 class="text-xl-semibold text-ink-gray-9">{{ page.title }}</h3>
						<p class="mt-1 text-lg text-ink-gray-6 lg:text-base">{{ page.summary }}</p>
						<div class="mt-4 flex gap-2 lg:mt-auto lg:pt-4">
							<Button
								size="lg"
								variant="solid"
								class="min-h-11 flex-1"
								icon-left="lucide-presentation"
								:label="__('Present')"
								@click="router.push(`/share/${page.name}`)"
							/>
							<Button
								size="lg"
								variant="outline"
								class="min-h-11 flex-1"
								icon-left="lucide-share"
								:label="__('Share link')"
								@click="openSheet('share', { page })"
							/>
						</div>
					</div>
				</article>
			</div>
		</section>

		<section class="mt-10 px-5 lg:px-0" :aria-label="__('Library')">
			<Head :title="__('Library')" />
			<p class="text-lg text-ink-gray-6 lg:text-base">{{ __("Tracts, books and Scripture that anyone may share. They are free to read, with no login.") }}</p>
			<ul class="mt-3 grid gap-3 lg:grid-cols-2">
				<li v-for="item in library" :key="item.name" class="flex items-center gap-3.5 rounded-7 border border-outline-gray-2 p-3">
					<BookCover :item="item" class="h-[88px] w-16 shrink-0" />
					<span class="min-w-0 flex-1">
						<span class="block text-lg-medium text-ink-gray-9">{{ item.title }}</span>
						<span class="mt-0.5 block text-lg text-ink-gray-6 lg:text-base">{{ item.author }}</span>
						<span class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-base text-ink-gray-6">
							<span>{{ KINDS[item.kind] }}</span>
							<span aria-hidden="true">·</span>
							<span>{{ getReadingTime(item.reading_minutes) }}</span>
							<Badge v-if="item.audience === 'For members'" theme="blue" size="sm" :label="__('For members')" />
						</span>
					</span>
					<Button
						size="lg"
						variant="ghost"
						class="min-h-11 min-w-11"
						icon="lucide-share"
						:label="__('Share link for {0}', [item.title])"
						@click="openSheet('share', { page: item })"
					/>
				</li>
			</ul>
		</section>

		<section class="mt-10 px-5 lg:px-0" :aria-label="__('Tracts')">
			<Head :title="__('Tracts')" />
			<p class="text-lg text-ink-gray-6 lg:text-base">{{ __("Printed by your church. Each one has a QR code that opens the page.") }}</p>
			<ul class="mt-3 grid gap-3 lg:grid-cols-3">
				<li v-for="tract in tracts" :key="tract.name" class="flex items-center gap-3.5 rounded-7 border border-outline-gray-2 p-3">
					<span class="h-[72px] w-14 shrink-0 overflow-hidden rounded-3 shadow-sm"><Cover :kind="tract.cover" /></span>
					<span class="min-w-0 flex-1">
						<span class="block text-lg-medium text-ink-gray-9">{{ tract.title }}</span>
						<span class="mt-0.5 block text-lg text-ink-gray-6 lg:text-base">{{ tract.summary }}</span>
					</span>
					<Button
						size="lg"
						variant="ghost"
						class="min-h-11 min-w-11"
						icon="lucide-printer"
						:label="__('Print QR cards for {0}', [tract.title])"
						@click="toast.success(__('A sheet of ten {0} cards is ready to print', [tract.title]))"
					/>
				</li>
			</ul>
		</section>

		<div class="mt-10 grid grid-cols-1 gap-10 px-5 lg:grid-cols-2 lg:gap-12 lg:px-0">
			<section :aria-label="__('Good questions to ask')">
				<Head :title="__('Good questions to ask')" />
				<ul class="mt-1 divide-y divide-outline-gray-1">
					<li v-for="question in goodQuestions" :key="question" class="flex min-h-14 items-center py-3 text-p-lg text-ink-gray-8">{{ question }}</li>
				</ul>
			</section>
			<section :aria-label="__('Your links')">
				<Head :title="__('Your links')" />
				<ul v-if="hasShared" class="mt-1 divide-y divide-outline-gray-1">
					<li v-for="page in gospelPages" :key="page.name" class="flex min-h-14 items-center gap-3.5 py-3">
						<span class="size-11 shrink-0 overflow-hidden rounded-4"><Cover :kind="page.cover" /></span>
						<span class="min-w-0 flex-1">
							<span class="block truncate text-lg-medium text-ink-gray-9">{{ page.title }}</span>
							<span class="mt-0.5 block text-lg text-ink-gray-6 lg:text-base">{{ getRepliesLabel(page) }}</span>
						</span>
					</li>
				</ul>
				<Empty
					v-else
					class="mt-3"
					icon="lucide-send"
					:title="__('You have not shared a page yet')"
					:text="__('Share a page, and the replies to your links show here.')"
				/>
				<p class="mt-3 text-lg text-ink-gray-6 lg:text-base">{{ __("Replies only. The app does not record who opens a link.") }}</p>
			</section>
		</div>
	</div>
</template>

<script setup lang="ts">
import { Badge, Button, toast } from "frappe-ui";
import { computed } from "vue";
import { useRouter } from "vue-router";

import { type GospelPage, type LibraryItem, goodQuestions, gospelPages, library, tracts } from "@/data/pages";
import { __ } from "@/data/translate";
import BookCover from "@/parts/BookCover.vue";
import Cover from "@/parts/Cover.vue";
import Empty from "@/parts/Empty.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { openSheet } from "@/ui";

const router = useRouter();
const hasShared = computed(() => gospelPages.some((page) => page.is_shared));
const KINDS: Record<LibraryItem["kind"], string> = { Tract: __("Tract"), Book: __("Book"), Scripture: __("Scripture") };

function getReadingTime(minutes: number): string {
	if (minutes < 60) return __("{0} min read", [minutes]);
	return __("{0} h {1} min read", [Math.floor(minutes / 60), minutes % 60]);
}

function getRepliesLabel(page: GospelPage): string {
	if (!page.is_shared) return __("Not shared yet");
	if (!page.reply_count) return __("No replies yet");
	return page.reply_count === 1 ? __("1 reply") : __("{0} replies", [page.reply_count]);
}
</script>
