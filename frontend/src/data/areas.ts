import { call } from "./api";

/** The leader's areas and teams (api/visits.py). Every call needs a signal. A person stands here by their key. */

export interface AreaRow {
	name: string;
	area_name: string;
	town: string;
	team: string;
	church_title: string | null;
	doors: number;
	next_on: string | null;
}

export interface StreetValues {
	name?: string;
	street: string;
	side: "Both sides" | "Odd numbers" | "Even numbers";
	first_number?: number;
	last_number?: number;
	extra_numbers: string;
}

export interface AreaValues {
	name: string;
	area_name: string;
	town: string;
	church: string;
	team: string;
	streets: StreetValues[];
	assignment: { on: string; note: string; users: string[] } | null;
}

export interface AreaForm {
	area: AreaValues | null;
	churches: { church: string; title: string; site: string }[];
	/** A leader of some churches cannot leave the church empty. */
	needs_church: boolean;
	teams: { name: string; members: string[] }[];
	/** Everyone who can be chosen, and everyone in these teams. */
	people: { user: string; full_name: string }[];
}

const API = "evangelizeit.api.visits";

export function getAreas(): Promise<AreaRow[]> {
	return call<AreaRow[]>(`${API}.get_areas`, {}, "GET");
}

export function getAreaForm(area: string | null): Promise<AreaForm> {
	return call<AreaForm>(`${API}.get_area_form`, area ? { area } : {}, "GET");
}

/** Make or change an area. The order of the streets is the order of the walk. */
export function saveArea(values: {
	area: string | null;
	area_name: string;
	town: string;
	church: string;
	team: string;
	streets: StreetValues[];
}): Promise<string> {
	return call<string>(`${API}.save_area`, values);
}

export function saveTeam(team: string, members: string[], isNew: boolean): Promise<string> {
	return call<string>(`${API}.save_team`, { team, members, is_new: isNew });
}

/** Give the area to members of its team on one day. With no day, nobody has it. */
export function assignArea(area: string, users: string[], on: string, note: string): Promise<void> {
	return call(`${API}.assign_area`, { area, users, on: on || null, note });
}

export function deleteArea(area: string): Promise<void> {
	return call(`${API}.delete_area`, { area });
}

/** Frappe's print view of an area: the doors and a QR code. */
export function getCardLink(area: string): string {
	const params = new URLSearchParams({ doctype: "Eit Area", name: area, format: "Eit Area Card", no_letterhead: "1", trigger_print: "1" });
	return `/printview?${params}`;
}
