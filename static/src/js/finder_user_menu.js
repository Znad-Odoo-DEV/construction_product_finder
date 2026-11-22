/** @odoo-module **/

import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

/**
 * The switch. It lives in the user's own menu, so nobody needs the Settings
 * app: a user in the group turns the assistant on here and the icon appears.
 * Users outside the group never see the entry.
 */
function finderMenuItem(env) {
    const finder = env.services.construction_product_finder;
    const available = Boolean(finder && finder.state.available);
    return {
        type: "item",
        id: "construction_product_finder",
        description: available && finder.state.enabled ? _t("AI Product Finder: On") : _t("AI Product Finder: Off"),
        callback: () => finder.toggleEnabled(),
        sequence: 35,
        show: () => available,
    };
}

registry.category("user_menuitems").add("construction_product_finder", finderMenuItem, { sequence: 35 });
