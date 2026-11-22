/** @odoo-module **/

import { Component, useExternalListener, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { FinderChat } from "./finder_chat";

/**
 * The icon in the top bar, and the floating panel it opens.
 *
 * Drawn only for a user who is in the group AND switched the assistant on;
 * both facts arrive with the session, so an ordinary page load costs nothing.
 */
export class FinderSystray extends Component {
    static template = "construction_product_finder.FinderSystray";
    static components = { FinderChat };
    static props = {};

    setup() {
        this.finder = useService("construction_product_finder");
        this.state = useState(this.finder.state);
        useExternalListener(window, "keydown", (ev) => {
            if (ev.key === "Escape" && this.state.open) {
                this.finder.toggleOpen(false);
            }
        });
    }

    get visible() {
        return this.state.available && this.state.enabled;
    }

    toggle() {
        this.finder.toggleOpen();
    }

    close() {
        this.finder.toggleOpen(false);
    }
}

registry.category("systray").add("construction_product_finder.systray", { Component: FinderSystray }, { sequence: 15 });
