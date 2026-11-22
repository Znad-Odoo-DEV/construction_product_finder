/** @odoo-module **/

import { Component, onMounted, onPatched, useRef, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

const ARABIC_RE = /[؀-ۿ]/;

/**
 * The conversation: messages, result cards, and the input line.
 *
 * Rendered in two places with the same state - the floating panel under the
 * systray icon (mode "panel") and the full-page client action (mode "page").
 */
export class FinderChat extends Component {
    static template = "construction_product_finder.FinderChat";
    static props = {
        mode: { type: String, optional: true },
        close: { type: Function, optional: true },
    };
    static defaultProps = { mode: "panel" };

    setup() {
        this.finder = useService("construction_product_finder");
        this.state = useState(this.finder.state);
        this.local = useState({ draft: "" });
        this.inputRef = useRef("input");
        this.fileRef = useRef("file");
        this.logRef = useRef("log");
        this.lastCount = 0;

        onMounted(() => {
            this.focusInput();
            this.scrollToEnd();
        });
        onPatched(() => {
            if (this.state.messages.length !== this.lastCount) {
                this.lastCount = this.state.messages.length;
                this.scrollToEnd();
            }
        });
    }

    get isEmpty() {
        return this.state.messages.length === 0;
    }

    get placeholder() {
        return _t("Describe the material… e.g. كبل نحاس 4 كور 10 ملم");
    }

    direction(text) {
        return ARABIC_RE.test(text || "") ? "rtl" : "ltr";
    }

    typeLabel(type) {
        return { consu: _t("Goods"), service: _t("Service"), combo: _t("Combo") }[type] || type;
    }

    scoreClass(score) {
        if (score >= 80) {
            return "o_finder_score_high";
        }
        if (score >= 50) {
            return "o_finder_score_mid";
        }
        return "o_finder_score_low";
    }

    focusInput() {
        this.inputRef.el?.focus();
    }

    scrollToEnd() {
        const el = this.logRef.el;
        if (el) {
            el.scrollTop = el.scrollHeight;
        }
    }

    async send(text) {
        const question = (text ?? this.local.draft).trim();
        if (!question) {
            return;
        }
        this.local.draft = "";
        await this.finder.ask(question);
        this.focusInput();
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.send();
        } else if (ev.key === "Escape" && this.props.close) {
            this.props.close();
        }
    }

    onExample(text) {
        this.send(text);
    }

    pickFile() {
        this.fileRef.el?.click();
    }

    async onFile(ev) {
        const file = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        if (!file) {
            return;
        }
        const note = this.local.draft;
        this.local.draft = "";
        await this.finder.askDocument(file, note);
        this.focusInput();
    }

    searchLine(item) {
        this.send(item.query || item.description);
    }

    formatQuantity(item) {
        if (item.quantity === null || item.quantity === undefined) {
            return item.unit || "";
        }
        const qty = Number.isInteger(item.quantity) ? item.quantity : Number(item.quantity).toLocaleString();
        return `${qty} ${item.unit || ""}`.trim();
    }

    documentLabel(doc) {
        const types = {
            quotation: _t("Quotation"),
            invoice: _t("Invoice"),
            purchase_order: _t("Purchase order"),
            boq: _t("Bill of quantities"),
            delivery_note: _t("Delivery note"),
            other: _t("Document"),
        };
        return types[doc.document_type] || types.other;
    }

    onClarify(option) {
        this.send(option);
    }

    openProduct(productId) {
        if (this.props.close) {
            this.props.close();
        }
        return this.finder.openProduct(productId);
    }

    reset() {
        this.finder.reset();
        this.focusInput();
    }
}
