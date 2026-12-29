# Technician Application

This folder covers the 34 backend APIs in the supplied Flutter review: 18 GET and 16 POST endpoints. The supplied totals say 19 GET and 15 POST, but the numbered endpoint list contains 18 GET and 16 POST. It also includes the two endpoints defined without call references. Action and payload examples produce 45 request files in total.

## Start

1. Select Technician UAT, Technician Release, or Technician Local.
2. Set tech_username and the secret tech_password in Bruno.
3. Run Authentication and Profile / Login. The response script saves tech_sid.
4. Set task, job, item, vehicle and warehouse variables from GET responses.
5. Send each request separately. POST requests change server data.

Credentials and session IDs are blank. Bruno stores secret values locally. Login clears an old session variable if login fails.

## Folders

| Folder | Use |
| --- | --- |
| Authentication and Profile | Login, logout, startup session, profile and password |
| Tasks and Jobs | Accept/reject tasks, start tasks, create/update jobs, job actions and images |
| Vehicles and Lookups | Vehicle details, customer-filtered vehicle search, item details and material permissions |
| Inventory and Transfers | Inventory, transfer targets, requests, issues, handovers, approvals and returns |
| Chat | Job history and message publishing |
| Defined Only | Task resource and job item options, without Flutter call references |

## Filters and bodies

GET parameters appear in Bruno's Params tab. Vehicle search uses doctype=Vehicle, txt and a JSON filters object with custom_customer. Use {} to remove the customer filter. Task/job/transfer detail requests use their required identifiers. Chat history supports limit. My Transfers has separate requests for all transfers and an exact workflow_state filter.

V2 My Tasks, My Warehouse Inventory and Transfer Targets accept no server-side search or pagination arguments. The Flutter client filters their responses. Do not add V3 filters to these V2 endpoints.

POST requests include editable JSON bodies. Transfer items use arrays of item codes. Material Request and Material Issue resolve warehouses on the server. Material Handover requires tech_target_warehouse. Returns use Store, Damage or Lost per item. Creation returns message.name. Copy that value to tech_transfer before Submit Transfer.

Task actions use accept/reject. Reject requires reject_comment. Transfer actions use Approve/Reject. Reject requires reject_reason. Job actions use done/hold/reopen. done and hold require comment. For hold, an optional hold_until_date can be added.

Update Job has separate install, swap and replacement examples. replaced_items replaces the full saved list. Include all rows you want to keep. Use valid item codes, vehicle types and chargeable reasons from GET responses.

Upload Job Image uses multipart/form-data with job, comment and an images file field. Set tech_image_path to an existing absolute image path on the computer running Bruno. Add more images rows for multiple files. Do not set the multipart Content-Type header manually. Delete Job Image needs the child-row name from Get Job Images.

## Environments

- UAT: https://uat-fleet-billing-syncwave.frappe.cloud
- Release: https://fleettracktz.frappe.cloud
- Local: http://fleet.localhost:8000

Request shapes were checked against the local Flutter lib/ source and Fleet V2 backend. Live responses were not tested. Socket.IO, Firebase, map tiles and image downloads are outside this collection.
