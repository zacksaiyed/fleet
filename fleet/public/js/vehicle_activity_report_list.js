{
    const doctype = "Vehicle Activities";
    const settings = frappe.listview_settings[doctype] || {};
    const previous_onload = settings.onload;
    settings.onload = function (listview) {
        if (previous_onload) previous_onload.call(this, listview);
        listview.page.add_inner_button(__("Download All Vehicle Activities"), () => {
            frappe.require("/assets/fleet/js/vehicle_report_download.js", () => {
                frappe.fleet.download_vehicle_report();
            });
        }).addClass("btn-primary");
        if (frappe.model.can_create("Vehicle Activities")) {
            listview.page.add_inner_button(__("Bulk Import"), () => {
                frappe.new_doc("Vehicle Activities", { is_bulk: 1 });
            });
        }
    };
    frappe.listview_settings[doctype] = settings;
}
