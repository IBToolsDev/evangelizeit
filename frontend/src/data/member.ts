import { computed } from "vue";

import { call } from "./api";
import { type MemberSettings, boot, updateMember } from "./boot";

/** The settings a member changes in the You sheet. */
export type EditableSettings = Pick<
	MemberSettings,
	"people_per_day" | "reminder_hour" | "reminders_on" | "safe_mode" | "name_on_links" | "has_started"
>;

/** Safe mode, set by the member or for the whole site: nothing private stays on the phone. */
export const isSafeMode = computed(() => boot.member.safe_mode || boot.settings.safe_mode_for_everyone);

/** Save some of the member's settings on the server, then show the server's answer everywhere. */
export async function setSettings(values: Partial<EditableSettings>): Promise<void> {
	updateMember(await call<MemberSettings>("evangelizeit.api.member.set_settings", values));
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
