<template>
	<!-- The member's own church website, then those of this site for leaders. Nothing new connects while an app on this site is connected. -->
	<section v-if="link || (people.other_sites && people.switch_on)" class="mt-5" aria-labelledby="church-title">
		<h2 id="church-title" class="text-base-medium text-ink-gray-6">{{ __("Church") }}</h2>
		<div class="mt-1 flex items-start gap-4 px-2 py-3">
			<span :class="link?.status === 'Linked' ? 'lucide-link' : 'lucide-church'" class="mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
			<div class="min-w-0 flex-1">
				<p class="break-words text-lg text-ink-gray-8">{{ memberTitle }}</p>
				<p class="mt-0.5 text-p-base text-ink-gray-6">{{ memberLine }}</p>
				<Button v-if="link" size="lg" variant="ghost" class="-ms-3 mt-1 min-h-11" :label="__('Disconnect')" :loading="busy === 'unlink'" @click="confirmUnlink()" />
				<Button v-else size="lg" variant="subtle" class="mt-2 min-h-11" :label="__('Connect')" :loading="busy === 'link'" @click="connectMe()" />
			</div>
		</div>
	</section>

	<section v-if="boot.is_leader && (!people.connected || hasSites)" class="mt-5" aria-labelledby="church-sites-title">
		<h2 id="church-sites-title" class="text-base-medium text-ink-gray-6">{{ __("Church connections") }}</h2>
		<div v-if="hasSites" class="mt-1 grid gap-1">
			<Switch
				:model-value="people.switch_on"
				class="you-row"
				size="md"
				padded
				icon="lucide-send"
				:label="__('Send replies to the church')"
				:description="switchHelp"
				@update:model-value="(value: boolean) => run('switch', () => setConnection('church_sites', value))"
			/>
			<div v-if="!people.connected && siteChurchOptions.length" class="px-2 py-2">
				<Select
					v-if="canChooseSiteChurch"
					:model-value="people.site_church?.church ?? null"
					size="lg"
					class="w-full"
					:options="siteChurchOptions"
					:label="__('Church of this site')"
					:placeholder="__('Choose the church of this site')"
					@update:model-value="(value) => confirmSiteChurch(String(value))"
				/>
				<p v-else class="text-lg text-ink-gray-8">{{ __("Church of this site: {0}", [people.site_church!.title]) }}</p>
				<p class="mt-1 text-p-base text-ink-gray-6">{{ siteChurchHelp }}</p>
			</div>
		</div>
		<ul class="mt-1 divide-y divide-outline-gray-1">
			<li v-for="site in people.sites" :key="site.host" class="flex items-start gap-4 px-2 py-3">
				<span class="lucide-church mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<div class="min-w-0 flex-1">
					<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
						<p class="min-w-0 break-words text-lg text-ink-gray-8">{{ site.title }}</p>
						<Badge size="lg" :theme="THEMES[site.status] ?? 'gray'" :label="STATUS_LABELS[site.status]" />
					</div>
					<p class="mt-0.5 break-all text-p-base text-ink-gray-6">{{ site.host }}</p>
					<p v-if="site.status === 'Waiting'" class="mt-1 text-p-base text-ink-gray-6">
						{{ __("The church office of {0} has a notice. They approve this site in Churchit.", [site.title]) }}
					</p>
					<p v-if="site.last_error" class="mt-1 text-p-base text-ink-gray-6">{{ __("Last problem: {0}", [getProblem(site.last_error)]) }}</p>
					<div class="mt-2 flex flex-wrap gap-2">
						<Button
							v-if="canConnectAgain(site)"
							size="lg"
							variant="subtle"
							class="min-h-11"
							:label="__('Connect again')"
							:loading="busy === `again ${site.host}`"
							@click="run(`again ${site.host}`, () => startConnect(site.host, true))"
						/>
						<Button
							v-if="CHECKED.includes(site.status)"
							size="lg"
							variant="subtle"
							class="min-h-11"
							:label="__('Check now')"
							:loading="busy === `check ${site.host}`"
							@click="run(`check ${site.host}`, () => checkChurchSite(site.host))"
						/>
						<Button
							v-if="STOPPABLE.includes(site.status)"
							size="lg"
							variant="ghost"
							class="min-h-11"
							:label="__('Stop')"
							:loading="busy === `stop ${site.host}`"
							@click="confirmStop(site)"
						/>
					</div>
				</div>
			</li>
			<li v-if="!people.connected">
				<button class="flex min-h-14 w-full items-start gap-4 px-2 py-3 text-start" @click="openSheet('churchsite', { kind: 'site' })">
					<span class="lucide-plus mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
					<span class="min-w-0 flex-1">
						<span class="block text-lg text-ink-gray-8">{{ __("Connect a church website") }}</span>
						<span class="mt-0.5 block text-p-base text-ink-gray-6">{{
							__("Send replies to a church that uses Churchit on another website. The church office approves this site once.")
						}}</span>
					</span>
					<span class="lucide-chevron-right mt-0.5 size-5 shrink-0 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
				</button>
			</li>
		</ul>
	</section>
</template>

<script setup lang="ts">
import { Badge, Button, Select, Switch, dialog } from "frappe-ui";
import { computed, ref } from "vue";

import { type ChurchSite, type ChurchSiteStatus, boot } from "@/data/boot";
import { STATUS_LABELS, checkChurchSite, setSiteChurch, startConnect, stopChurchSite, unlink } from "@/data/churchSites";
import { setConnection } from "@/data/member";
import { loadReplies } from "@/data/replies";
import { __ } from "@/data/translate";
import { openSheet, showError } from "@/ui";

const THEMES: Partial<Record<ChurchSiteStatus, "green" | "amber" | "red">> = { Connected: "green", Waiting: "amber", "Not approved": "red" };
const CHECKED: ChurchSiteStatus[] = ["Waiting", "Connected", "Stopped by the church", "Not approved"];
const STOPPABLE: ChurchSiteStatus[] = ["Waiting", "Connected"];
const AGAIN: ChurchSiteStatus[] = ["Registered", "Stopped here", "Removed by the church"];

const NOT_CHURCHIT = __("the website does not answer as a Churchit site now.");
const BUSY = __("the website was busy.");
/** The last problem of a church website, by its code (church_sites/errors.py). Every other code is a refusal. */
const PROBLEMS: Record<string, string> = {
	unreachable: __("the website did not answer."),
	interface: NOT_CHURCHIT,
	redirect: NOT_CHURCHIT,
	answer: NOT_CHURCHIT,
	DailyCapReached: BUSY,
	TooManyWaiting: BUSY,
	RateLimitExceededError: BUSY,
	WrongClock: __("the clocks of the website and of this site are more than 5 minutes apart."),
	SignatureRefused: __("the website did not accept the key of this site."),
	UnknownSite: __("the website does not know this site."),
};

const people = computed(() => boot.connections.people);
const link = computed(() => people.value.church_link);
/** There is something to turn off or to stop, also while an app on this site is connected. */
const hasSites = computed(() => people.value.switch_on || people.value.sites.length > 0);
const switchHelp = computed(() =>
	people.value.connected
		? __("Replies now go to {0} on this site.", [people.value.title])
		: __("With the friend's name, contact details and message"),
);
/** The button that waits for the server. */
const busy = ref("");

const memberTitle = computed(() => {
	if (link.value) return link.value.status === "Linked" ? __("Connected to {0}", [link.value.site_title]) : __("Waiting for {0}", [link.value.site_title]);
	const church = people.value.site_church;
	return church ? __("Connect your {0} account", [church.title]) : __("Connect your church");
});
const memberLine = computed(() => {
	if (!link.value) return __("The app then knows your church and whether you are an adult. Your list and your friends stay on this site.");
	if (link.value.status === "Waiting") return __("The church office must approve this site first. You do not need to do anything.");
	return link.value.church_title ? __("Your church: {0}", [link.value.church_title]) : link.value.host;
});

/** The churches that connected websites list. A title that two websites use also shows its website. */
const siteChurchOptions = computed(() => {
	const churches = people.value.sites
		.filter((site) => site.status === "Connected")
		.flatMap((site) => site.churches.map((church) => ({ ...church, host: site.host })));
	const current = people.value.site_church;
	if (current && !churches.some((church) => church.church === current.church)) churches.push(current);
	return churches.map(({ church, title, host }) => {
		const isRepeated = churches.filter((other) => other.title === title).length > 1;
		return { value: church, label: isRepeated ? `${title} (${host})` : title };
	});
});
const canChooseSiteChurch = computed(() => !people.value.site_church || boot.is_system_manager);
const siteChurchHelp = computed(() => {
	const use = __("Replies of members who did not connect their own church go to this church.");
	if (boot.is_system_manager) return use;
	return `${use} ${people.value.site_church ? __("Only a System Manager can change it.") : __("You can set it once. Only a System Manager can change it.")}`;
});

function canConnectAgain(site: ChurchSite): boolean {
	return !people.value.connected && (AGAIN.includes(site.status) || site.last_error === "SignatureRefused");
}

/** The code of the last problem in plain words. */
function getProblem(code: string): string {
	return PROBLEMS[code] ?? __("the website refused the last request ({0}).", [code]);
}

async function run(name: string, action: () => Promise<void>): Promise<void> {
	busy.value = name;
	try {
		await action();
		// It says which replies can go to the church, and Follow-up can be open behind this sheet.
		await loadReplies();
	} catch (error) {
		showError(error);
	} finally {
		busy.value = "";
	}
}

/** With a church of this site there is nothing to look for: one tap opens the sign-in there. */
function connectMe(): void {
	const church = people.value.site_church;
	if (church) run("link", () => startConnect(church.host, false));
	else openSheet("churchsite", { kind: "member" });
}

function confirmUnlink(): void {
	dialog.danger({
		title: __("Disconnect from {0}?", [link.value!.site_title]),
		message: __("Replies that went to the church stay with the church."),
		confirmLabel: __("Disconnect"),
		onConfirm: () => run("unlink", unlink),
	});
}

function confirmStop(site: ChurchSite): void {
	dialog.danger({
		title: __("Stop sending replies to {0}?", [site.title]),
		message: __("Withdrawals still go to the church."),
		confirmLabel: __("Stop"),
		onConfirm: () => run(`stop ${site.host}`, () => stopChurchSite(site.host)),
	});
}

/** A leader can choose only once, so the choice asks first. */
function confirmSiteChurch(church: string): void {
	const title = siteChurchOptions.value.find((option) => option.value === church)?.label ?? church;
	if (boot.is_system_manager) {
		run("church", () => setSiteChurch(church));
		return;
	}
	dialog.confirm({
		title: __("Make {0} the church of this site?", [title]),
		message: __("You can set it once. Only a System Manager can change it."),
		confirmLabel: __("Choose"),
		onConfirm: () => run("church", () => setSiteChurch(church)),
	});
}
</script>
