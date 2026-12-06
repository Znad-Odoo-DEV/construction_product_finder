/** @odoo-module **/

import { Component, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { FinderChat } from "./finder_chat";

/** The same conversation, full page, reached from the Inventory menu. */
export class FinderAction extends Component {
    static template = "construction_product_finder.FinderAction";
    static components = { FinderChat };
    props = useProps({ ...standardActionServiceProps });
}

registry.category("actions").add("construction_product_finder.chat", FinderAction);
