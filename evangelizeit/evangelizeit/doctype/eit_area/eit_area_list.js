// This source code is freely given for the sake of the gospel (Matthew 10:8)
// and is licensed under MIT No Attribution (MIT-0).

frappe.listview_settings["Eit Area"] = {
	add_fields: ["area_name"],
	before_render() {
		// The map view names a pin by the record's UUID: show the area name in its popup.
		const view = cur_list;
		if (view?.doctype !== "Eit Area" || view.view_name !== "Map") return;
		view.get_popup_content = (feature) => {
			const row = view.data.find((area) => area.name === feature.properties.name);
			const title = frappe.utils.escape_html(row?.area_name || feature.properties.name);
			return frappe.utils.get_form_link("Eit Area", feature.properties.name, true, title);
		};
	},
};
