<template>
	<PageTop :title="areaId ? __('Edit area') : __('New area')" back="/areas" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-5 lg:px-8 lg:pt-7">
		<div v-if="isLoading" class="grid gap-3" :aria-label="__('Loading the area')">
			<Skeleton class="h-16 rounded-6" />
			<Skeleton class="h-40 rounded-6" />
		</div>
		<Empty v-else-if="error" art="cloud" :title="__('The area did not load')" :text="error">
			<Button size="lg" class="mt-4 min-h-11" :label="__('Try again')" @click="load()" />
		</Empty>
		<form v-else class="grid gap-8" @submit.prevent="save()">
			<section class="grid gap-4" :aria-label="__('Area')">
				<TextInput v-model="form.area_name" size="lg" :label="__('Name')" :placeholder="__('For example: North End')" :maxlength="140" />
				<TextInput v-model="form.town" size="lg" :label="__('Town')" :maxlength="60" />
				<Select v-if="churches.length" v-model="form.church" size="lg" class="w-full" :label="__('Church')" :placeholder="__('Choose a church')" :options="churches" />
			</section>

			<section :aria-label="__('Streets')">
				<Head :title="__('Streets')"><span class="text-lg text-ink-gray-6 lg:text-base">{{ __("{0} doors", [doorCount]) }}</span></Head>
				<p class="text-p-base text-ink-gray-6">{{ __("In the order you walk them.") }}</p>
				<ul class="mt-3 grid gap-3">
					<li v-for="(street, index) in form.streets" :key="index" class="grid gap-3 rounded-7 border border-outline-gray-2 p-4">
						<TextInput v-model="street.street" size="lg" :label="__('Street')" :maxlength="60" />
						<Select v-model="street.side" size="lg" class="w-full" :label="__('Side')" :options="SIDE_OPTIONS" />
						<div class="grid grid-cols-2 gap-3">
							<TextInput v-model="street.first_number" type="number" size="lg" min="1" inputmode="numeric" :label="__('From number')" />
							<TextInput v-model="street.last_number" type="number" size="lg" min="1" inputmode="numeric" :label="__('To number')" />
						</div>
						<TextInput v-model="street.extra_numbers" size="lg" :label="__('Other numbers')" :placeholder="__('12A, 14B')" />
						<div class="flex justify-end gap-2">
							<Button
								v-if="index > 0"
								size="lg"
								variant="ghost"
								class="min-h-11 min-w-11"
								icon="lucide-arrow-up"
								:label="__('Walk {0} earlier', [street.street || __('this street')])"
								@click="moveUp(index)"
							/>
							<Button
								size="lg"
								variant="ghost"
								class="min-h-11 min-w-11"
								icon="lucide-trash-2"
								:label="__('Remove {0}', [street.street || __('this street')])"
								@click="form.streets.splice(index, 1)"
							/>
						</div>
					</li>
				</ul>
				<Button size="lg" class="mt-3 min-h-11 w-full" icon-left="lucide-plus" :label="__('Add a street')" @click="addStreet()" />
			</section>

			<section class="grid gap-4" :aria-label="__('Team')">
				<Head :title="__('Team')" />
				<Select v-model="form.team" size="lg" class="w-full" :label="__('Team')" :options="teamOptions" @update:model-value="pickTeam" />
				<TextInput v-if="form.team === NEW_TEAM" v-model="newTeam" size="lg" :label="__('Name of the new team')" :maxlength="140" />
				<div v-if="form.team">
					<p class="mb-1.5 text-base text-ink-gray-6">{{ __("Members") }}</p>
					<MultiSelect v-model="members" size="lg" class="w-full" :options="peopleOptions" :placeholder="__('Choose members')" :aria-label="__('Members')" />
					<p class="mt-1.5 text-p-base text-ink-gray-6">{{ __("A team can be on more than one area. Its members see the doors of each.") }}</p>
				</div>
			</section>

			<section v-if="form.team" class="grid gap-4" :aria-label="__('Visit day')">
				<Head :title="__('Visit day')" />
				<DatePicker v-model="day" size="lg" :label="__('Day')" :placeholder="__('Pick a day')" />
				<template v-if="day">
					<fieldset class="grid gap-2">
						<legend class="mb-1.5 text-base text-ink-gray-6">{{ __("Who goes") }}</legend>
						<label v-for="user in members" :key="user" class="flex min-h-11 items-center gap-3">
							<Checkbox :model-value="!staying.includes(user)" size="md" @update:model-value="(goes) => setGoes(user, !!goes)" />
							<span class="text-lg text-ink-gray-8">{{ getPersonName(user) }}</span>
						</label>
					</fieldset>
					<TextInput v-model="note" size="lg" :label="__('Note (optional)')" :placeholder="__('For example: 10:00 at the church parking lot')" :maxlength="140" />
					<Button size="lg" variant="ghost" class="min-h-11 justify-self-start" :label="__('Clear the day')" @click="day = ''" />
				</template>
			</section>

			<Button type="submit" size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :loading="isSaving" />

			<div v-if="areaId" class="grid gap-2 sm:grid-cols-2">
				<Button size="lg" class="min-h-11" icon-left="lucide-door-open" :label="__('View doors')" @click="router.push(`/visits/${areaId}`)" />
				<Button size="lg" class="min-h-11" icon-left="lucide-printer" :label="__('Print area card')" @click="printCard()" />
				<Button size="lg" variant="ghost" theme="red" class="min-h-11 sm:col-span-2" icon-left="lucide-trash-2" :label="__('Delete area')" @click="remove()" />
			</div>
		</form>
	</div>
</template>

<script setup lang="ts">
import { Button, Checkbox, DatePicker, MultiSelect, Select, Skeleton, TextInput, dialog, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { ApiError } from "@/data/api";
import { type AreaForm, type StreetValues, assignArea, deleteArea, getAreaForm, getCardLink, saveArea, saveTeam } from "@/data/areas";
import { __ } from "@/data/translate";
import { loadVisits } from "@/data/visits";
import Empty from "@/parts/Empty.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { showError } from "@/ui";

const NEW_TEAM = "__new__";
const SIDE_OPTIONS = [
	{ value: "Both sides", label: __("Both sides") },
	{ value: "Odd numbers", label: __("Odd numbers") },
	{ value: "Even numbers", label: __("Even numbers") },
];

const route = useRoute();
const router = useRouter();
const areaId = computed(() => (route.params.area === "new" ? null : String(route.params.area)));

const options = ref<AreaForm | null>(null);
const form = ref({ area_name: "", town: "", church: "", team: "", streets: [] as StreetValues[] });
const newTeam = ref("");
/** The keys of the team's members. */
const members = ref<string[]>([]);
const day = ref("");
/** Members who do not go on the visit day. */
const staying = ref<string[]>([]);
const note = ref("");
const isLoading = ref(true);
const isSaving = ref(false);
const error = ref("");

const churches = computed(() => {
	const list = options.value?.churches ?? [];
	if (!list.length) return [];
	const isRepeated = (title: string) => list.filter((church) => church.title === title).length > 1;
	const named = list.map((church) => ({
		value: church.church,
		label: isRepeated(church.title) && church.site ? `${church.title} (${church.site})` : church.title,
	}));
	return options.value?.needs_church ? named : [{ value: "", label: __("No church") }, ...named];
});
const teamOptions = computed(() => [
	{ value: "", label: __("No team yet") },
	...(options.value?.teams ?? []).map((team) => ({ value: team.name, label: team.name })),
	{ value: NEW_TEAM, label: __("New team") },
]);
const peopleOptions = computed(() => (options.value?.people ?? []).map((person) => ({ value: person.user, label: person.full_name })));
/** About as many doors as the server will list: the ranges by side, and the other numbers. */
const doorCount = computed(() => form.value.streets.reduce((total, street) => total + countDoors(street), 0));

watch(areaId, load, { immediate: true });

async function load(): Promise<void> {
	error.value = "";
	isLoading.value = true;
	try {
		options.value = await getAreaForm(areaId.value);
		fill(options.value);
	} catch (failure) {
		if (!(failure instanceof ApiError)) throw failure;
		error.value = failure.message;
	} finally {
		isLoading.value = false;
	}
}

function fill(data: AreaForm): void {
	const area = data.area;
	form.value = {
		area_name: area?.area_name ?? "",
		town: area?.town ?? "",
		church: area?.church ?? (data.churches.length === 1 ? data.churches[0].church : ""),
		team: area?.team ?? "",
		streets: (area?.streets ?? []).map((street) => ({ ...street, first_number: street.first_number || undefined, last_number: street.last_number || undefined })),
	};
	if (!area) addStreet();
	newTeam.value = "";
	pickTeam();
	day.value = area?.assignment?.on ?? "";
	note.value = area?.assignment?.note ?? "";
	staying.value = area?.assignment ? members.value.filter((user) => !area.assignment!.users.includes(user)) : [];
}

function addStreet(): void {
	form.value.streets.push({ street: "", side: "Both sides", extra_numbers: "" });
}

function moveUp(index: number): void {
	const [street] = form.value.streets.splice(index, 1);
	form.value.streets.splice(index - 1, 0, street);
}

function pickTeam(): void {
	members.value = [...(options.value?.teams.find((team) => team.name === form.value.team)?.members ?? [])];
}

function setGoes(user: string, goes: boolean): void {
	staying.value = goes ? staying.value.filter((other) => other !== user) : [...staying.value, user];
}

function getPersonName(user: string): string {
	return options.value!.people.find((person) => person.user === user)!.full_name;
}

function countDoors(street: StreetValues): number {
	const extra = street.extra_numbers.split(",").filter((number) => number.trim()).length;
	const first = Number(street.first_number);
	const last = Number(street.last_number);
	if (!first || last < first) return extra;
	if (street.side === "Both sides") return extra + last - first + 1;
	const parity = street.side === "Odd numbers" ? 1 : 0;
	const start = first % 2 === parity ? first : first + 1;
	return extra + (start > last ? 0 : Math.floor((last - start) / 2) + 1);
}

async function save(): Promise<void> {
	const { area_name, team } = form.value;
	const teamName = team === NEW_TEAM ? newTeam.value.trim() : team;
	if (!area_name.trim()) return void toast.error(__("Give the area a name."));
	if (team && (!teamName || !members.value.length)) return void toast.error(__("Give the team a name and at least one member."));
	isSaving.value = true;
	try {
		const before = options.value?.teams.find((item) => item.name === teamName)?.members;
		if (team && (team === NEW_TEAM || String(before) !== String(members.value))) {
			await saveTeam(teamName, members.value, team === NEW_TEAM);
			// A second try of Save changes this team and does not add it again.
			options.value!.teams = [...options.value!.teams.filter((item) => item.name !== teamName), { name: teamName, members: [...members.value] }];
			form.value.team = teamName;
		}
		const name = await saveArea({ area: areaId.value, ...form.value, team: teamName });
		if (teamName && (day.value || options.value?.area?.assignment)) {
			await assignArea(name, members.value.filter((user) => !staying.value.includes(user)), day.value, note.value.trim());
		}
		toast.success(__("Saved"));
		loadVisits();
		if (areaId.value) await load();
		else await router.replace(`/areas/${name}`);
	} catch (failure) {
		showError(failure);
	} finally {
		isSaving.value = false;
	}
}

function printCard(): void {
	window.open(getCardLink(areaId.value!), "_blank", "noopener");
}

function remove(): void {
	const name = areaId.value!;
	dialog.danger({
		title: __("Delete {0}?", [form.value.area_name]),
		message: __("Its door visits go too. Every Do not visit stays."),
		confirmLabel: __("Delete area"),
		onConfirm: async () => {
			try {
				await deleteArea(name);
				toast.success(__("Area deleted"));
				loadVisits();
				router.replace("/areas");
			} catch (failure) {
				showError(failure);
			}
		},
	});
}
</script>
