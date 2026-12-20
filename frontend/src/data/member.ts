import { dayjs } from "frappe-ui";
import { computed } from "vue";

import { call } from "./api";
import { type Boot, type ConnectionName, type MemberSettings, boot, keepBoot, updateMember } from "./boot";
import { __ } from "./translate";

/** The settings a member changes in the You sheet. */
export type EditableSettings = Pick<
	MemberSettings,
	"people_per_day" | "reminder_hour" | "reminders_on" | "safe_mode" | "name_on_links" | "connect_hidden_until"
>;

/** Safe mode, set by the member or for the whole site: nothing private stays on the phone. */
export const isSafeMode = computed(() => boot.member.safe_mode || boot.settings.safe_mode_for_everyone);

/** True while the member chose Not now on the connect card (for 30 days). */
export const isConnectCardHidden = computed(
	() => Boolean(boot.member.connect_hidden_until) && boot.member.connect_hidden_until! >= dayjs().format("YYYY-MM-DD"),
);

/** What connecting each app on the site gives, in one line. */
export const CONNECTION_BENEFITS: Record<ConnectionName, string> = {
	people: __("Connect it, and each friend you reach goes to your church's follow-up as a Connection Card."),
	outreach: __("Connect it, and your own outreach totals show on your missions page."),
	church_finder: __("Connect it, and a friend who lives far away can find a church near them."),
};

/** True when the member may connect or disconnect another app: a leader or a System Manager. */
export const canConnect = computed(() => boot.is_leader || boot.is_system_manager);

/** True when the connect card shows on Follow-up: the people app is on the site, not connected, and not put off. */
export const isConnectOffered = computed(() => {
	const people = boot.connections.people;
	return canConnect.value && people.available && !people.connected && !isConnectCardHidden.value;
});

/** Save some of the member's settings on the server, then show the server's answer everywhere. */
export async function setSettings(values: Partial<EditableSettings>): Promise<void> {
	updateMember(await call<MemberSettings>("evangelizeit.api.member.set_settings", values));
}

/** Keep the member's answer to "Are you 18 or older?", for when the people provider has no age. */
export async function setAge(isAdult: boolean): Promise<void> {
	updateMember(await call<MemberSettings>("evangelizeit.api.member.set_age", { is_adult: isAdult }));
}

/** Make a new share key. A link with the old key then opens its page with no sharer. */
export async function newShareKey(): Promise<void> {
	const shareKey = await call<string>("evangelizeit.api.member.new_share_key");
	updateMember({ share_key: shareKey });
}

/** End the member's sessions on every other phone and computer. */
export async function signOutOtherDevices(): Promise<void> {
	await call("evangelizeit.api.member.sign_out_other_devices");
}

/** Connect or disconnect another IBTools app on the site. Leaders and System Managers only. */
export async function setConnection(name: ConnectionName, connected: boolean): Promise<void> {
	boot.connections = await call<Boot["connections"]>("evangelizeit.api.settings.set_connection", { name, connected });
	keepBoot();
}

/** Hide the connect card on Follow-up for 30 days. The row in the You sheet stays. */
export function hideConnectCard(): Promise<void> {
	return setSettings({ connect_hidden_until: dayjs().add(30, "day").format("YYYY-MM-DD") });
}
