<template>
	<PageTop :title="__('Areas')" back="/visits">
		<template #desktop>
			<Button icon-left="lucide-plus" :label="__('New area')" @click="router.push('/areas/new')" />
		</template>
	</PageTop>
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-5 lg:px-8 lg:pt-7">
		<p class="text-p-lg text-ink-gray-7">
			{{ __("An area is the streets that a team walks. Plan each one here and give it to a team.") }}
		</p>
		<Button v-if="isMobile" size="lg" variant="solid" class="mt-4 min-h-11 w-full" icon-left="lucide-plus" :label="__('New area')" @click="router.push('/areas/new')" />

		<div v-if="isLoading" class="mt-5 grid gap-3" :aria-label="__('Loading the areas')">
			<Skeleton class="h-16 rounded-6" />
			<Skeleton class="h-16 rounded-6" />
		</div>
		<Empty v-else-if="error" class="mt-5" art="cloud" :title="__('The areas did not load')" :text="error">
			<Button size="lg" class="mt-4 min-h-11" :label="__('Try again')" @click="load()" />
		</Empty>
		<Empty v-else-if="!areas.length" class="mt-5" art="map" :title="__('No areas yet')" :text="__('Add the streets of a neighborhood and give them to a team.')" />
		<ul v-else class="mt-5 divide-y divide-outline-gray-1">
			<li v-for="area in areas" :key="area.name">
				<RouterLink :to="`/areas/${area.name}`" class="flex min-h-[72px] items-center gap-3 py-2.5">
					<span class="min-w-0 flex-1">
						<span class="block truncate text-lg-medium text-ink-gray-9">{{ area.area_name }}</span>
						<span class="block text-p-base text-ink-gray-6">{{ getLine(area) }}</span>
					</span>
					<span class="lucide-chevron-right size-5 shrink-0 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
				</RouterLink>
			</li>
		</ul>
	</div>
</template>

<script setup lang="ts">
import { Button, Skeleton } from "frappe-ui";
import { onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { ApiError } from "@/data/api";
import { type AreaRow, getAreas } from "@/data/areas";
import { onRefresh } from "@/data/refresh";
import { __ } from "@/data/translate";
import { formatDate } from "@/dates";
import Empty from "@/parts/Empty.vue";
import PageTop from "@/parts/PageTop.vue";
import { isMobile } from "@/ui";

const router = useRouter();
const areas = ref<AreaRow[]>([]);
const isLoading = ref(true);
const error = ref("");

onMounted(load);
onRefresh(load);

async function load(): Promise<void> {
	error.value = "";
	isLoading.value = !areas.value.length;
	try {
		areas.value = await getAreas();
	} catch (failure) {
		if (!(failure instanceof ApiError)) throw failure;
		error.value = failure.message;
	} finally {
		isLoading.value = false;
	}
}

function getLine(area: AreaRow): string {
	// "24 doors" stays on one line.
	const doors = __("{0} doors", [area.doors]).replaceAll(" ", "\u00a0");
	const parts = [area.town, area.church_title, area.team || __("No team"), doors];
	if (area.next_on) parts.push(formatDate(area.next_on, "short"));
	return parts.filter(Boolean).join(" · ");
}
</script>
