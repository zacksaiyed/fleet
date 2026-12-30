# Panic Button and Immobilizer tracking

**Business rules confirmed on 2026-12-30.** Fleet source targets ERPNext 16.61.0 and Frappe 16.68.0. No site has been migrated or configured.

## Confirmed scope

| Accessory | Item field `serial_no_series` | First two numbers for a fresh series | Multiple units on one vehicle | Customer charge |
|---|---|---|---|---|
| Panic Button | `PB_.#####` | `PB_00001`, `PB_00002` | Yes | Installation per unit |
| Immobilizer | `IM-.###` | `IM-001`, `IM-002` | Yes | Installation per unit |

The company owns the hardware throughout receipt, transfer, installation and removal. A customer warehouse records company stock held at the customer. Installing an accessory must not sell it, deduct it from company stock or start a subscription. Other accessories, GPS and SIM rules stay unchanged.

**Charge one installation fee per physical unit installed.** Count each distinct serial installed in the job once, even when several units share the same SKU and vehicle. Two panic buttons and one immobilizer in one job incur two Panic Button installation fees and one Immobilizer installation fee at their respective rates. A repeated scan or billing retry adds no charge.

## ERPNext setup after approval

Use one stock Item per model with `is_stock_item = 1`, a whole-unit UOM, `has_serial_no = 1` and the corresponding series above. Each physical unit receives its own ERPNext Serial No. Physically label it and scan or select the same number at every handoff. No new numbering service, per-unit Item masters or custom stock balance is needed.

The dot separates the prefix and counter. The underscore in `PB_` and the hyphen in `IM-` remain visible. The hash count sets the minimum numeric width. After `IM-999` the native series produces `IM-1000`. It does not wrap. Check existing numbers and counters before allocating labels.

## Receipt and number-wise upload

1. Verify **Activate Serial / Batch No for Item** in Stock Settings, the SKU, UOM, warehouse, company and approved series on a disposable site. Confirm serial-wise valuation separately. A series for an Item master names the SKU. The Item's Serial Number Series names its individual pieces.
2. For a supplier purchase, use a Purchase Receipt for the actual stock SKU and quantity. For a separately authorized non-purchase intake, use a Material Receipt Stock Entry with the appropriate valuation. Pick one intake route per movement. Do not receive the same purchase twice.
3. For new unlabeled units, let the inward transaction generate the serials from the series. Print or otherwise attach the matching labels before distribution. For preallocated labels, use the transaction row's serial/batch selector and its CSV import. Do not generate a second set for an uploaded list. Agree how to prevent overlap between preallocated and future generated ranges.
4. Reconcile the distinct submitted serials to the receipt quantity and warehouse. The CSV contains identifiers. Stock quantity changes through a submitted stock transaction. An upload alone is insufficient.

Use a separate serial-only CSV for each Item row. Each file has one `Serial No` column. The receipt supplies the SKU, company and warehouse. These synthetic examples illustrate the requested formats for an isolated test. They do not reserve numbers and must not be imported into live stock.

- [100 Panic Button serials](examples/accessory-serials-demo.csv) from `PB_00001` to `PB_00100`.
- [100 Immobilizer serials](examples/immobilizer-serials-demo.csv) from `IM-001` to `IM-100`.

Restrict file access, reject blank or repeated numbers and mismatched prefixes, and verify availability against existing serials. Require the distinct unit count to match accepted quantity before posting. Use automatic generation for new receipts unless numbers were already allocated.

ERPNext evidence in apps/erpnext/erpnext includes `stock/doctype/item/item.py` (cant_change and stock settings checks), `stock/serial_batch_bundle.py` (set_auto_serial_batch_entries_for_inward and get_auto_created_serial_nos), `public/js/utils/serial_no_batch_selector.js` (download_csv_file) and `stock/doctype/serial_and_batch_bundle/serial_and_batch_bundle.py` (get_serial_batch_from_csv and parse_csv_file_to_get_serial_batch). See [Serial and Batch Bundle](https://docs.frappe.io/erpnext/serial-and-batch-bundle), [Purchase Receipt](https://docs.frappe.io/erpnext/purchase-receipt) and [Stock Entry](https://docs.frappe.io/erpnext/stock-entry).

## Fleet setup

Until the Material Transfer Item serial field is synced, the Item picker and barcode checks reserve the entire item code for pending transfers. Serial-based transfers require the serial fields on Material Transfer Item, Job Item, Swap Items and Vehicle Item.

1. On an approved isolated site, sync the Fleet DocTypes, exported Sales Invoice Item custom fields and Material Transfer Workflow fixture together. Review the existing workflow against the fixture before migration. Check that the two Support Team return transitions apply only to a completed Removal job with reversed job warehouses and serial rows. Build Fleet assets and reload Desk. No automatic data conversion is included.
2. Create leaf Item Groups named exactly `Panic Button` and `Immobilizer`. Enable Installation and disable Subscription on both. Use the matching Item Type on each stock SKU. Fleet sets the series, serialization and stock flags on new Items and disables sales of the hardware. Existing stock needs a cutover review. Leave the shared Item warehouse and lock empty. Use the **Accessory Serial Numbers** button on the Item to inspect units.
3. Create a separate active non-stock sales service for each installation type. In **Fleet Billing Settings → Item Type Billing Rules**, open each accessory row and choose its **Installation Service Item**. Use dedicated service codes. Configure an effective customer component price for the accessory group or a selling price for its service. Fleet resolves prices on the installation date and stops billing on a missing or nonpositive price. Confirm currency, taxes and revenue accounts with Finance.
4. Check Warehouse and Serial No read access for assigned technicians and approving staff. Use the Global Defaults stock company for the store, employee-linked technician warehouse and customer-linked customer warehouse. Verify Company and User Permissions, including a denied cross-warehouse test. This feature grants no new blanket access to serials or warehouse records.

## Daily use

- On an editable **Material Transfer**, select the source warehouse and click **Add Accessories**. Choose a Panic Button or Immobilizer item. **Available Qty** counts visible active serials in that warehouse and company, excluding installed units, open reservations and serials already on the form.
- Enter a whole **Qty**. Choose the exact serials manually or click **Select by Qty** to select the oldest serial records first. Confirm the labels against the physical units. For a Material Return, choose the return type for this group. Click **Add Units** to add one row per serial. Repeat for a different item or return type. Scanning individual labels and using **Accessory Serial No** still work.
- Save and approve through the existing workflow. Availability is checked again on save and approval. The picker does not create a stock voucher. Approval creates the standard Stock Entry with each selected unit. All other items retain one unit per row. Job-generated transfers continue to use the job's serials.
- Select **Accessory** for an existing vehicle or **Installation** for a new vehicle. Save the Job with its assigned technician and customer. Choose **Select Accessories**, choose the action and item, tick the physical serial numbers, then click **Add Selected**. The Job has no manual quantity field. Each selected unit becomes a separate row. Repeat for another model. Removal lists only units installed on this vehicle. Checkup supports installation and removal. Swap also allows moving an old unit to the new vehicle. Re-Installation uses technician stock. The server checks the Item, source warehouse, customer, employee, stock company, active assignment and other pending work. Completion transfers custody and records the installation job on each Vehicle Item. Use a Removal job for returns. A completed job's stock entry cannot be cancelled independently of the assignment.
- For Checkup replacements, include the removed unit and its replacement. When multiple units of the same model are removed, select **Replaced Accessory Serial No** on each replacement. In a swap, a reused unit stays in the customer warehouse. New technician stock moves to the customer. Existing Fleet chargeability rules apply to Checkup, Re-Installation and Swap jobs.
- Generate a customer **Sales Invoice**. Each chargeable job and serial produces a quantity-one service line, even if the accessory has since been removed. The installation table and Fleet Sales Invoice print format show **Total Installation Qty** for positive, non-waived installation lines across all pages. The total includes other chargeable installations and excludes subscriptions. A draft or submitted invoice reserves that event. Deleting the draft or cancelling the invoice releases it. Payment refresh uses the same job and serial. Stock stays company-owned. Accessory charges are excluded from Sales Order and advance-order previews. Use the invoice flow for these charges.
- Review **Daily Job Details** and **Vehicle Item Warehouse Status**. The warehouse report links currently installed units to the serial, installation job and permitted submitted stock and invoice records. A reused swap unit can have no new stock voucher. Use ERPNext serial history for past movements.

### Technician payloads

Call `GET /api/method/fleet.v2.task_v2.get_job_accessories?job=JOB-0001` with the assigned technician's session. The response under `message` contains `technician`, `vehicle` and `selected`. The first two lists contain item records with `item`, `item_name`, `item_type`, `brand` and `serial_nos`. Use the serial number as the selection key. To reopen, match the saved `selected` rows by serial and movement direction. A reused swap unit has both a removal and an installation row. Another job's reservations are excluded. Selections become reservations on save.

Send the complete relevant lists to `POST /api/method/fleet.v2.task_v2.update_job`. A row accepts one `serial_no` or a nonempty `serial_nos` array. Omit Qty. The Item code alone cannot identify which physical units to move. Leave existing device rows in any list being replaced.

```json
{
  "job": "JOB-0001",
  "set_items": [
    {"item": "PB-MODEL-A", "serial_nos": ["PB_00001", "PB_00002"], "installed_or_removed": "Installed"},
    {"item": "IM-MODEL-B", "serial_no": "IM-001", "installed_or_removed": "Installed"}
  ]
}
```

| Job type | Selection and request |
|---|---|
| Installation, Accessory, Re-Installation | Use technician units in `set_items` as above. Keep the job's existing chargeability settings. |
| Removal | Use vehicle units with `installed_or_removed` set to `Removed`. Each company-owned unit returns to the technician. |
| Checkup | Use `set_items` for independent moves. For a replacement send `replaced_items` with one `old_asset`, `old_serial_no`, `new_asset`, `new_serial_no` pair per row and the chargeability decision. Send only one of these full lists per save. |
| Swap | Use `asset_mapping` with `item`, `serial_nos` and `move_to` set to `New Vehicle` or `My Assets`. Use `new_assets` with `item` and `serial_nos` for technician stock. Include the required new vehicle details. |

V2 inventory and V3 inventory expose selectable serials on accessory items. Existing inventory quantity fields describe physical stock. V2 transfer and return requests also accept `serial_nos` alongside the existing per-row fields. Single serial requests and ordinary item codes remain supported.

## Acceptance example

Receive 100 panic buttons, transfer ten to one technician and install two distinct units on the same vehicle in one job. Assume no other movements.

| Event | Store | Technician | Customer warehouse | Company total |
|---|---:|---:|---:|---:|
| Submit receipt | 100 | 0 | 0 | 100 |
| Transfer ten units | 90 | 10 | 0 | 100 |
| Install PB_00001 and PB_00002 | 90 | 8 | 2 | 100 |
| Invoice two installation fees | 90 | 8 | 2 | 100 |
| Return PB_00001 to the technician | 90 | 9 | 1 | 100 |

The installation subtotal before tax is twice the Panic Button unit rate. Repeating invoice generation must leave exactly two charges, one for each serial. PB_00002 must remain installed after the return. Cancelling the service invoice reverses the financial charge only. An authorized return or reversal of the stock movement changes custody. Check the same flow for Immobilizers and a mixed job. Confirm rates, tax treatment and reinstallation or warranty policy before release.

## Approval and verification

- Review Stock Settings, the stock and billing companies, valuation and existing SKU history before migration. ERPNext can block changes to serial tracking on traded Items. Assess a new SKU and audited cutover where required. Do not alter old ledger rows.
- On the approved test site run `fleet.tests.test_job_stock_movement`, `fleet.tests.test_job_completion` and `fleet.tests.test_item_type_billing_rules`, then the full Fleet suite. Test two units from the same SKU, a duplicate serial, simultaneous claims, wrong warehouse, denied access, repeat submissions, partial returns, replacement, cancellation and rebilling. Verify the submitted ledger and GL, audit history, absence of subscription charges and unchanged GPS and SIM behavior on isolated MariaDB.
- For rollback, stop new assignments and reconcile dependent transactions in reverse order. Do not remove serial references from posted history. Require a tested restore plan before migration.

**Offline verification.** Frappe NamingSeries.validate accepted both requested patterns. parse_naming_series used a synthetic counter with site-specific hooks disabled. The installed ERPNext CSV parser read 100 unique quantity-one rows in each example. Fleet validates the numbers on the bundle. Verify duplicate rejection through the complete posting flow because the CSV parser alone accepts duplicates. Offline coverage is in `fleet/tests/test_accessory_units.py` and `fleet/tests/test_accessory_desk.js`. No site, live series counter, inventory, billing or migration was exercised.


## Technician app cards

The Assets dashboard and Job stock pickers read `fleet.v3.inventory_v3.card_view` for ordered cards and physical Qty, then match `get_select_items` by Item Group in the same warehouse. Enable installation on an Item Group to show its card, including zero stock. Local SIM opens item codes directly. IoT SIM groups codes by linked device, including an unlinked subgroup when applicable. The app does not assign unspecified SIMs to either card.

The assigned Job lookup `get_job` and the task-scoped `get_vehicle_details` return the same group hierarchy. Each saved unit counts once. Checkup counts replacement pairs under the old unit. The flat old asset, replacement, removal and swap lists remain available alongside their grouped forms. The app posts to the existing V2 update endpoint using the item code and serial for each selected unit. An empty serial list disables selection. Physical Qty can exceed the available serial count due to permissions and reservations.

Release the Fleet V3 endpoints before the updated technician client. Reverting the client restores its previous V2 reads. These card changes require no schema update and do not post stock.
