/** @odoo-module **/

import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { user } from "@web/core/user";
import { _t } from "@web/core/l10n/translation";
import { reactive } from "@odoo/owl";

/**
 * One conversation for the whole web client.
 *
 * The systray panel and the full-page action both draw the same state, so a
 * question asked in the panel is still there when the user opens the page,
 * and the follow-up context ("4 كور" after "كبل نحاس") survives navigation.
 */
const EXAMPLES = [
    "كبل نحاس 4 كور 10 ملم",
    "PVC elbow 2 inch",
    "خشب كونتر 18 ملم",
    "GI cable tray 300mm",
    "باب خشب مقاوم للحريق",
    "LED panel light 60x60",
];

function nextId() {
    nextId.counter = (nextId.counter || 0) + 1;
    return nextId.counter;
}

export const finderService = {
    dependencies: ["orm", "action", "notification"],
    start(env, { orm, action, notification }) {
        const info = session.construction_product_finder || {};
        const state = reactive({
            available: Boolean(info.available),
            enabled: Boolean(info.enabled),
            manager: Boolean(info.manager),
            open: false,
            busy: false,
            reading: false,
            messages: [],
            understanding: null,
            examples: EXAMPLES,
        });

        function push(message) {
            state.messages.push({ id: nextId(), ...message });
        }

        return {
            state,

            toggleOpen(open = !state.open) {
                state.open = open;
            },

            async toggleEnabled() {
                try {
                    const enabled = await orm.call("res.users", "action_toggle_product_finder", [[user.userId]]);
                    state.enabled = Boolean(enabled);
                    if (!state.enabled) {
                        state.open = false;
                    }
                    notification.add(
                        state.enabled ? _t("AI Product Finder is on.") : _t("AI Product Finder is off."),
                        { type: "success" }
                    );
                } catch (error) {
                    notification.add(_t("The AI Product Finder could not be switched."), { type: "danger" });
                    throw error;
                }
            },

            reset() {
                state.messages.splice(0, state.messages.length);
                state.understanding = null;
            },

            async ask(text) {
                const question = (text || "").trim();
                if (!question || state.busy) {
                    return;
                }
                push({ role: "user", text: question });
                state.busy = true;
                try {
                    const context = state.understanding ? { understanding: state.understanding } : {};
                    const answer = await orm.call("construction.product.finder", "ask", [question, context]);
                    state.understanding = answer.understanding || null;
                    push({
                        role: "assistant",
                        text: answer.reply,
                        clarification: answer.clarification,
                        groups: answer.groups || [],
                        language: answer.language,
                        meta: answer.meta || {},
                    });
                } catch (error) {
                    push({
                        role: "assistant",
                        error: true,
                        text: _t("Something went wrong while searching. Please try again."),
                        groups: [],
                        meta: {},
                    });
                    throw error;
                } finally {
                    state.busy = false;
                }
            },

            /**
             * A quotation as a file: read it, match every line to the catalogue.
             * The file never touches the server's disk; it goes as base64 to
             * the model (or the PDF text layer) and only the lines come back.
             */
            async askDocument(file, note = "") {
                if (!file || state.busy) {
                    return;
                }
                const data = await new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
                    reader.onerror = () => reject(reader.error);
                    reader.readAsDataURL(file);
                });
                push({ role: "user", text: (note || "").trim(), attachment: file.name });
                state.busy = true;
                state.reading = true;
                try {
                    const answer = await orm.call("construction.product.finder", "ask_document", [file.name, data, note || ""]);
                    push({
                        role: "assistant",
                        text: answer.reply,
                        document: answer.document,
                        items: answer.items || [],
                        groups: [],
                        language: answer.language,
                        meta: answer.meta || {},
                    });
                } catch (error) {
                    push({
                        role: "assistant",
                        error: true,
                        text: _t("The document could not be read. Please try again."),
                        groups: [],
                        meta: {},
                    });
                    throw error;
                } finally {
                    state.busy = false;
                    state.reading = false;
                }
            },

            openProduct(productId) {
                return action.doAction({
                    type: "ir.actions.act_window",
                    res_model: "product.template",
                    res_id: productId,
                    views: [[false, "form"]],
                    target: "current",
                });
            },

            openPage() {
                state.open = false;
                return action.doAction("construction_product_finder.action_construction_product_finder_chat");
            },
        };
    },
};

registry.category("services").add("construction_product_finder", finderService);
