frappe.ui.form.on("Payment Entry", {

    refresh(frm) {

        [
            "custom_payment_transaction_upload",
            "custom_payment_transaction_details",
            "custom_original_amount"
        ].forEach(fieldname => {

            frm.set_df_property(
                fieldname,
                "read_only",
                1
            );

        });

    }

});