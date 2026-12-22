<template>
	<PageTop :title="__('Share')" />
	<div class="mx-auto w-full max-w-[40rem] pb-12 pt-4 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<div v-if="isLoadingPages" class="grid gap-3.5 px-5 sm:grid-cols-2 lg:px-0 xl:grid-cols-3" role="status" :aria-label="__('Loading')">
			<Skeleton v-for="index in 4" :key="index" class="h-64 rounded-8" />
		</div>
		<div v-else-if="!pages.length" class="px-5 lg:px-0">
			<Empty :art="pagesError ? 'cloud' : 'page'" :title="pagesError ? __('The pages did not load') : __('No pages yet')" :text="pagesError || __('A page editor of your church publishes pages in the desk.')">
				<Button v-if="pagesError" size="lg" class="mt-4 min-h-11" :label="__('Try again')" @click="loadPages()" />
			</Empty>
		</div>
		<template v-else>
			<section aria-labelledby="present-title">
				<div class="px-5 lg:px-0">
					<h2 id="present-title" class="text-xl-semibold text-ink-gray-9">{{ __("Present or send") }}</h2>
				</div>
				<div class="snap-row mt-3 flex gap-3.5 px-5 lg:grid lg:grid-cols-2 lg:gap-4 lg:px-0 xl:grid-cols-3" style="scroll-padding-inline: 1.25rem">
					<article
						v-for="page in gospelPages"
						:key="page.name"
						class="flex w-[78%] shrink-0 flex-col overflow-hidden rounded-8 bg-surface-gray-2 sm:w-[46%] lg:w-auto"
					>
						<RouterLink :to="`/share/${page.name}`" class="block aspect-[16/10] w-full" :aria-label="__('Present {0}', [page.title])">
							<Cover :kind="page.cover" :image="page.image" />
						</RouterLink>
						<div class="flex flex-1 flex-col p-4">
							<h3 class="text-xl-semibold text-ink-gray-9">{{ page.title }}</h3>
							<p class="mt-1 text-lg text-ink-gray-6 lg:text-base">{{ page.summary }}</p>
							<div class="mt-auto flex flex-wrap gap-2 pt-4">
								<Button
									size="lg"
									variant="solid"
									class="min-h-11 flex-1"
									icon-left="lucide-presentation"
									:label="__('Present')"
									@click="router.push(`/share/${page.name}`)"
								/>
								<Button size="lg" variant="outline" class="min-h-11 flex-1" icon-left="lucide-share" :label="__('Share')" @click="openSheet('share', { page })" />
							</div>
						</div>
					</article>
				</div>
			</section>

			<section v-if="library.length" class="mt-10 px-5 lg:px-0" :aria-label="__('Library')">
				<Head :title="__('Library')" />
				<p class="text-lg text-ink-gray-6 lg:text-base">{{ __("Tracts, books and Scripture to read, send or print. Anyone may share them.") }}</p>
				<ul class="mt-3 grid gap-3 lg:grid-cols-2">
					<LibraryRow v-for="item in library" :key="item.name" :item="item" />
				</ul>
			</section>

			<section v-if="memberPages.length" class="mt-10 px-5 lg:px-0" :aria-label="__('For members')">
				<Head :title="__('For members')" />
				<p class="text-lg text-ink-gray-6 lg:text-base">{{ __("Help for you before you talk with someone.") }}</p>
				<ul class="mt-3 grid gap-3 lg:grid-cols-2">
					<LibraryRow v-for="item in memberPages" :key="item.name" :item="item" />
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
					<ul v-if="sharedPages.length" class="mt-1 divide-y divide-outline-gray-1">
						<li v-for="page in sharedPages" :key="page.name" class="flex min-h-14 items-center gap-3.5 py-3">
							<span class="size-11 shrink-0 overflow-hidden rounded-4"><Cover :kind="page.cover" :image="page.image" /></span>
							<span class="min-w-0 flex-1">
								<span class="block truncate text-lg-medium text-ink-gray-9">{{ page.title }}</span>
								<span class="mt-0.5 block text-lg text-ink-gray-6 lg:text-base">{{ getRepliesLabel(page.reply_count) }}</span>
							</span>
						</li>
					</ul>
					<Empty
						v-else
						class="mt-3"
						art="plane"
						:title="__('You have not shared a page yet')"
						:text="__('Share a page, and the replies to your links show here.')"
					/>
					<p class="mt-3 text-lg text-ink-gray-6 lg:text-base">{{ __("Replies only. The app does not record who opens a link.") }}</p>
				</section>
			</div>
		</template>
	</div>
</template>

<script setup lang="ts">
import { Button, Skeleton } from "frappe-ui";
import { computed, onMounted } from "vue";
import { useRouter } from "vue-router";

import { goodQuestions, gospelPages, isLoadingPages, keepGospelPages, library, loadPages, memberPages, pages, pagesError } from "@/data/pages";
import { __ } from "@/data/translate";
import Cover from "@/parts/Cover.vue";
import Empty from "@/parts/Empty.vue";
import Head from "@/parts/Head.vue";
import LibraryRow from "@/parts/LibraryRow.vue";
import PageTop from "@/parts/PageTop.vue";
import { openSheet } from "@/ui";

const router = useRouter();
const sharedPages = computed(() => pages.filter((page) => page.is_shared));

onMounted(async () => {
	await loadPages();
	await keepGospelPages();
});

function getRepliesLabel(count: number): string {
	if (!count) return __("No replies yet");
	return count === 1 ? __("1 reply") : __("{0} replies", [count]);
}
</script>
