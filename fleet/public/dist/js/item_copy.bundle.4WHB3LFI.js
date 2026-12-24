(() => {
  // ../fleet/fleet/public/js/item_copy.js
  (() => {
    const item_fields = /* @__PURE__ */ new Set(["item", "item_code", "items", "replace_against", "charge_item", "item_name"]);
    const item_headers = ["Item", "Item Code", "Item Name", "Code", "Device Number"].map((label) => __(label));
    function add_button(container, get_value) {
      var _a;
      if (!container)
        return;
      const existing_copy = container.querySelector('.copy-to-clipboard, .btn-copy, [data-action="copy"], [title="Copy"]:not(.fleet-item-copy)');
      if (existing_copy) {
        (_a = container.querySelector(".fleet-item-copy")) == null ? void 0 : _a.remove();
        return;
      }
      if (container.querySelector(".fleet-item-copy"))
        return;
      if (!get_value())
        return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-xs btn-link text-muted fleet-item-copy";
      button.title = __("Copy");
      button.setAttribute("aria-label", __("Copy"));
      button.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14"
			viewBox="0 0 16 16" aria-hidden="true">
			<path fill-rule="evenodd" clip-rule="evenodd" d="M6.936 2a2 2 0 0 0-2 2v.649h1V4a1 1 0 0 1 1-1h5.566a1 1 0 0 1 1 1v4.595a1 1 0 0 1-1 1h-.642v1h.642a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H6.936zM3.5 5.402a2 2 0 0 0-2 2v4.595a2 2 0 0 0 2 2h5.566a2 2 0 0 0 2-2V7.402a2 2 0 0 0-2-2H3.5zm-1 2a1 1 0 0 1 1-1h5.566a1 1 0 0 1 1 1v4.595a1 1 0 0 1-1 1H3.5a1 1 0 0 1-1-1V7.402z"
		stroke="none" fill="currentColor"></path>
		</svg>`;
      button.style.marginLeft = "6px";
      button.style.padding = "0 2px";
      button.style.lineHeight = "1";
      if (container.classList.contains("grid-static-col")) {
        container.style.position = "relative";
        container.style.setProperty("padding-right", "30px", "important");
        Object.assign(button.style, {
          position: "absolute",
          right: "3px",
          top: "50%",
          transform: "translateY(-50%)",
          marginLeft: "0",
          zIndex: "2"
        });
      }
      button.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        const value = get_value();
        if (value)
          frappe.utils.copy_to_clipboard(String(value));
      });
      container.appendChild(button);
    }
    function decorate_items(frm) {
      var _a;
      for (const field of Object.values(frm.fields_dict)) {
        if (!field.grid)
          continue;
        for (const row of field.grid.grid_rows || []) {
          for (const name of item_fields) {
            const wrapper2 = ((_a = row.wrapper) == null ? void 0 : _a[0]) || row.wrapper;
            const cell = wrapper2 == null ? void 0 : wrapper2.querySelector(`.grid-static-col[data-fieldname="${name}"]`);
            const text = cell == null ? void 0 : cell.querySelector(".static-area");
            if (text && row.doc[name]) {
              text.title = String(row.doc[name]);
              Object.assign(text.style, {
                whiteSpace: "nowrap",
                overflowWrap: "normal",
                textOverflow: "ellipsis",
                overflow: "hidden"
              });
            }
            add_button(cell, () => row.doc[name]);
          }
        }
      }
      const wrapper = frm.wrapper[0] || frm.wrapper;
      wrapper.querySelectorAll(".frappe-control[data-fieldtype='HTML'] table").forEach((table) => {
        const headers = [...table.querySelectorAll("thead th")];
        const columns = headers.length ? headers : [...table.querySelectorAll("tr:first-child th")];
        columns.forEach((header, index) => {
          if (!item_headers.includes(header.textContent.trim()))
            return;
          table.querySelectorAll("tr").forEach((row) => {
            const cell = row.children[index];
            if (!cell || cell.tagName !== "TD")
              return;
            const input = cell.querySelector("input");
            const text = cell.textContent.trim();
            add_button(cell, () => input ? input.value : text);
          });
        });
      });
    }
    function setup(frm) {
      if (frm._fleet_item_copy_observer) {
        decorate_items(frm);
        return;
      }
      let scheduled = false;
      const observer = new MutationObserver(() => {
        if (scheduled)
          return;
        scheduled = true;
        requestAnimationFrame(() => {
          scheduled = false;
          decorate_items(frm);
        });
      });
      observer.observe(frm.wrapper[0] || frm.wrapper, { childList: true, subtree: true });
      frm._fleet_item_copy_observer = observer;
      decorate_items(frm);
    }
    for (const doctype of ["Job", "Vehicle", "Material Transfer", "Stock Entry", "Sales Invoice"]) {
      frappe.ui.form.on(doctype, { refresh: setup });
    }
  })();
})();
//# sourceMappingURL=item_copy.bundle.4WHB3LFI.js.map
