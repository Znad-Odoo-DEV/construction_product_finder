/** @odoo-module **/

import { registry } from "@web/core/registry";

/**
 * The user's path, end to end: the icon is there, the panel opens, a
 * question typed in Arabic returns the right card, and Open Product lands on
 * the product form. The user of the test is already in the group and has the
 * assistant switched on (see tests/test_ui.py).
 */
registry.category("web_tour.tours").add("construction_product_finder_tour", {
    url: "/odoo",
    steps: () => [
        {
            content: "The systray icon is visible for an enabled user",
            trigger: ".o_finder_systray_button",
            run: "click",
        },
        {
            content: "The panel opens on the empty state",
            trigger: ".o_finder_panel .o_finder_empty",
        },
        {
            content: "Type an Arabic description",
            trigger: ".o_finder_panel .o_finder_input textarea",
            run: "edit بدي كبل نحاس 4 كور 10 ملم",
        },
        {
            content: "Enter sends it",
            trigger: ".o_finder_panel .o_finder_input textarea",
            run: "press Enter",
        },
        {
            content: "The question shows as the user's bubble",
            trigger: ".o_finder_msg_user .o_finder_bubble:contains(كبل نحاس)",
        },
        {
            content: "The right product is the first card",
            trigger: ".o_finder_group .o_finder_card:first-child .o_finder_card_name:contains(Copper Cable 4C x 10mm)",
        },
        {
            content: "The wrong size is listed below it, not above",
            trigger: ".o_finder_group:has(.o_finder_card_name:contains(16mm))",
        },
        {
            content: "Follow up with just the size",
            trigger: ".o_finder_panel .o_finder_input textarea",
            run: "edit 16 ملم",
        },
        {
            trigger: ".o_finder_panel .o_finder_input textarea",
            run: "press Enter",
        },
        {
            content: "Now the 16mm cable is first",
            trigger: ".o_finder_msg_assistant:last-child .o_finder_group .o_finder_card:first-child .o_finder_card_name:contains(16mm)",
        },
        {
            content: "Open Product opens the product form",
            trigger: ".o_finder_msg_assistant:last-child .o_finder_card:first-child .o_finder_card_actions button",
            run: "click",
        },
        {
            trigger: ".o_form_view .o_field_widget[name='default_code'] input:value(CAB-CU-4C-16)",
        },
    ],
});
