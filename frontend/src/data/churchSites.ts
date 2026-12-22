import { computed } from "vue";

import { call } from "./api";
import { type ChurchSiteStatus, type PeopleConnection, boot, keepBoot } from "./boot";
import { __ } from "./translate";

interface Answer {
	people: PeopleConnection;
}

/** A church website at the address that a person typed. */
export interface FoundChurchSite {
	host: string;
	title: string;
	/** False while the church website takes no connections. */
	accepts: boolean;
	/** The status of this site there, null when it is new. */
	status: ChurchSiteStatus | null;
}

const API = "evangelizeit.api.church_sites";

/** What a leader reads for each status. */
export const STATUS_LABELS: Record<ChurchSiteStatus, string> = {
	Registered: __("Not used yet"),
	Waiting: __("Waiting for approval"),
	Connected: __("Connected"),
	"Stopped by the church": __("Stopped by the church"),
	"Stopped here": __("Stopped here"),
	"Not approved": __("Not approved"),
	"Removed by the church": __("Removed by the church"),
};

/** True when this site reaches a church on another website, or the member does. */
export const hasChurchWebsite = computed(() => {
	const people = boot.connections.people;
	return people.other_sites && (people.switch_on || people.sites.length > 0 || people.church_link !== null);
});

/** Look for a church website at an address that the person typed. */
export function findChurchSite(address: string): Promise<FoundChurchSite> {
	return call(`${API}.find_church_site`, { address });
}

/** Leave the app and sign in on the church website. forSite: a leader connects the church of this site. */
export async function startConnect(host: string, forSite: boolean): Promise<void> {
	const { url } = await call<{ url: string }>(`${API}.start_connect`, { host, for_site: forSite });
	window.location.assign(url);
}

/** Finish the sign-in with what the church website sent back. Resolves with true for a leader's sign-in. */
export async function finishConnect(code: string, state: string): Promise<boolean> {
	const answer = await call<Answer & { for_site: boolean }>(`${API}.finish_connect`, { code, state });
	keepPeople(answer);
	return answer.for_site;
}

/** End the member's own link. */
export async function unlink(): Promise<void> {
	keepPeople(await call<Answer>(`${API}.unlink`));
}

export async function setSiteChurch(church: string): Promise<void> {
	keepPeople(await call<Answer>(`${API}.set_site_church`, { church }));
}

/** Ask the church website now whether it approved this site. */
export async function checkChurchSite(host: string): Promise<void> {
	keepPeople(await call<Answer>(`${API}.check_church_site`, { host }));
}

export async function stopChurchSite(host: string): Promise<void> {
	keepPeople(await call<Answer>(`${API}.stop_church_site`, { host }));
}

function keepPeople(answer: Answer): void {
	boot.connections.people = answer.people;
	keepBoot();
}
