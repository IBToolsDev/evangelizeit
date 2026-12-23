// This source code is freely given for the sake of the gospel (Matthew 10:8)
// and is licensed under MIT No Attribution (MIT-0).

frappe.ui.form.on("Eit Settings", {
	refresh(frm) {
		const people = frm.doc.__onload?.people;
		if (!people) return;

		frm.set_df_property("connect_people", "label", __("Connect to {0}", [people.title]));
		if (people.problem) frm.set_intro(people.problem, "orange");
	},
});
