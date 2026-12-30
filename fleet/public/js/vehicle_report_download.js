frappe.provide("frappe.fleet");

frappe.fleet.download_vehicle_report = function (customer) {
    const link = document.createElement("a");
    const query = customer ? `?customer=${encodeURIComponent(customer)}` : "";
    link.href = frappe.urllib.get_full_url("/api/method/fleet.custom_py.vehicle_billing_report.download_report" + query);
    document.body.appendChild(link);
    link.click();
    link.remove();
};
