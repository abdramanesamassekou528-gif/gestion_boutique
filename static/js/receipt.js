// Saisie d'une réception : lignes dynamiques, conversion carton -> unité en direct,
// envoi unique grâce à la clé d'idempotence. Le serveur recalcule et valide tout :
// les totaux affichés ici ne sont qu'une aide.
(function () {
    "use strict";

    var form = document.getElementById("receipt-form");
    if (!form) { return; }

    var data = JSON.parse(document.getElementById("receipt-data").textContent);
    var API_URL = form.dataset.apiUrl;
    var DETAIL_URL = form.dataset.detailUrl;       // contient « /0/ » remplacé par l'identifiant

    var productsById = {};
    data.products.forEach(function (p) { productsById[p.id] = p; });

    var supplierSelect = document.getElementById("supplier");
    var linesEl = document.getElementById("lines");
    var addButton = document.getElementById("add-line");
    var totalEl = document.getElementById("grand-total");
    var errorEl = document.getElementById("receipt-error");
    var submitButton = document.getElementById("submit-button");
    var newEntryButton = document.getElementById("new-entry");

    var money = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
    var decimals = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 });
    var costFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });

    var lines = [];
    var idempotencyKey = AppApi.newKey();
    var sending = false;

    // --- Utilitaires -------------------------------------------------------

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined) { node.textContent = text; }
        return node;
    }

    function option(value, label) {
        var o = document.createElement("option");
        o.value = value;
        o.textContent = label;
        return o;
    }

    // « 1 200,5 » -> « 1200.5 » ; renvoie "" si ce n'est pas un nombre positif ou nul.
    function cleanNumber(text) {
        var value = String(text || "").replace(/[\s\u00a0]/g, "").replace(",", ".");
        return /^\d+(\.\d+)?$/.test(value) ? value : "";
    }

    function label(id, text) {
        var l = el("label", "form-label fw-semibold", text);
        l.htmlFor = id;
        return l;
    }

    // --- Erreurs -------------------------------------------------------------

    function flatten(details, out) {
        if (details === null || details === undefined) { return out; }
        if (typeof details === "string") { out.push(details); return out; }
        if (Array.isArray(details)) {
            details.forEach(function (d) { flatten(d, out); });
            return out;
        }
        Object.keys(details).forEach(function (k) { flatten(details[k], out); });
        return out;
    }

    function showError(message, details) {
        errorEl.textContent = "";
        errorEl.appendChild(el("strong", null, message));
        var extra = flatten(details, []).filter(function (t) { return t !== message; });
        if (extra.length) {
            var list = el("ul", "mb-0 mt-2");
            extra.slice(0, 6).forEach(function (t) { list.appendChild(el("li", null, t)); });
            errorEl.appendChild(list);
        }
        errorEl.hidden = false;
        errorEl.focus();
    }

    function clearError() {
        errorEl.hidden = true;
        errorEl.textContent = "";
    }

    // --- Lignes ----------------------------------------------------------------

    function unitChoices(product) {
        var choices = [{ id: product.unit_id, label: product.unit_label, factor: 1 }];
        product.conversions.forEach(function (c) {
            choices.push({ id: c.unit_id, label: c.label, factor: Number(c.factor) });
        });
        return choices;
    }

    function currentUnit(line) {
        var product = productsById[line.productSelect.value];
        if (!product) { return null; }
        var wanted = Number(line.unitSelect.value);
        var found = null;
        unitChoices(product).forEach(function (u) { if (u.id === wanted) { found = u; } });
        return found;
    }

    function refreshLine(line) {
        var product = productsById[line.productSelect.value];
        var unit = currentUnit(line);
        line.costLabel.textContent = unit ? "Coût par " + unit.label : "Coût unitaire";

        var qty = parseFloat(cleanNumber(line.qtyInput.value));
        var cost = parseFloat(cleanNumber(line.costInput.value));
        var hint = "";
        var total = 0;

        if (product && unit && !isNaN(qty) && qty > 0) {
            var base = qty * unit.factor;
            if (unit.factor !== 1) {
                hint = "= " + decimals.format(base) + " " + product.unit_label + " ajouté(s) au stock";
                if (!isNaN(cost)) {
                    hint += " · coût par " + product.unit_label + " : " + costFormat.format(cost / unit.factor) + " XOF";
                }
            }
            if (!isNaN(cost)) { total = qty * cost; }
        }
        line.hint.textContent = hint;
        line.hint.hidden = !hint;
        line.total = total;
        line.totalEl.textContent = total ? "Total ligne : " + money.format(Math.round(total)) + " XOF" : "";
        updateGrandTotal();
    }

    function updateGrandTotal() {
        var sum = lines.reduce(function (acc, l) { return acc + Math.round(l.total || 0); }, 0);
        totalEl.textContent = money.format(sum) + " XOF";
    }

    function onProductChange(line) {
        var product = productsById[line.productSelect.value];
        line.unitSelect.textContent = "";
        if (product) {
            unitChoices(product).forEach(function (u) {
                line.unitSelect.appendChild(option(u.id, u.label + (u.factor !== 1 ? " (" + decimals.format(u.factor) + " " + product.unit_label + ")" : "")));
            });
        }
        line.unitSelect.disabled = !product;
        refreshLine(line);
    }

    function renumber() {
        lines.forEach(function (line, index) {
            line.title.textContent = "Produit " + (index + 1);
            line.removeButton.hidden = lines.length === 1;
        });
    }

    function addLine() {
        var n = lines.length + 1;
        var uid = "line-" + Date.now() + "-" + n;
        var card = el("div", "line-card");

        var head = el("div", "line-card__head");
        var title = el("h3", "line-card__title", "Produit " + n);
        var removeButton = el("button", "btn btn-sm btn-outline-danger", "Retirer");
        removeButton.type = "button";
        head.appendChild(title);
        head.appendChild(removeButton);

        var productSelect = el("select", "form-select form-select-lg");
        productSelect.id = uid + "-product";
        productSelect.appendChild(option("", "Choisir un produit…"));
        data.products.forEach(function (p) {
            productSelect.appendChild(option(p.id, p.name + " (" + p.reference + ")"));
        });

        var unitSelect = el("select", "form-select form-select-lg");
        unitSelect.id = uid + "-unit";
        unitSelect.disabled = true;

        var qtyInput = el("input", "form-control form-control-lg");
        qtyInput.id = uid + "-qty";
        qtyInput.setAttribute("inputmode", "decimal");
        qtyInput.setAttribute("autocomplete", "off");
        qtyInput.placeholder = "0";

        var costInput = el("input", "form-control form-control-lg");
        costInput.id = uid + "-cost";
        costInput.setAttribute("inputmode", "decimal");
        costInput.setAttribute("autocomplete", "off");
        costInput.placeholder = "0";

        var costLabel = label(costInput.id, "Coût unitaire");
        var hint = el("p", "line-card__hint");
        hint.hidden = true;
        var totalEl2 = el("p", "line-card__total");

        var grid = el("div", "line-card__grid");
        var c1 = el("div"); c1.appendChild(label(unitSelect.id, "Unité reçue")); c1.appendChild(unitSelect);
        var c2 = el("div"); c2.appendChild(label(qtyInput.id, "Quantité")); c2.appendChild(qtyInput);
        var c3 = el("div"); c3.appendChild(costLabel); c3.appendChild(costInput);
        grid.appendChild(c1); grid.appendChild(c2); grid.appendChild(c3);

        var productBlock = el("div", "mb-3");
        productBlock.appendChild(label(productSelect.id, "Produit"));
        productBlock.appendChild(productSelect);

        card.appendChild(head);
        card.appendChild(productBlock);
        card.appendChild(grid);
        card.appendChild(hint);
        card.appendChild(totalEl2);
        linesEl.appendChild(card);

        var line = {
            card: card, title: title, removeButton: removeButton, productSelect: productSelect,
            unitSelect: unitSelect, qtyInput: qtyInput, costInput: costInput, costLabel: costLabel,
            hint: hint, totalEl: totalEl2, total: 0
        };
        lines.push(line);

        productSelect.addEventListener("change", function () { onProductChange(line); });
        unitSelect.addEventListener("change", function () { refreshLine(line); });
        qtyInput.addEventListener("input", function () { refreshLine(line); });
        costInput.addEventListener("input", function () { refreshLine(line); });
        removeButton.addEventListener("click", function () {
            if (lines.length === 1) { return; }
            lines.splice(lines.indexOf(line), 1);
            card.remove();
            renumber();
            updateGrandTotal();
        });

        renumber();
        productSelect.focus();
        return line;
    }

    // --- Envoi -------------------------------------------------------------------

    function buildPayload() {
        if (!supplierSelect.value) { showError("Choisissez le fournisseur."); supplierSelect.focus(); return null; }
        var payloadLines = [];
        for (var i = 0; i < lines.length; i++) {
            var l = lines[i];
            var where = "Produit " + (i + 1) + " : ";
            if (!l.productSelect.value) { showError(where + "choisissez un produit."); l.productSelect.focus(); return null; }
            var qty = cleanNumber(l.qtyInput.value);
            if (!qty || parseFloat(qty) <= 0) { showError(where + "saisissez une quantité supérieure à 0."); l.qtyInput.focus(); return null; }
            var cost = cleanNumber(l.costInput.value);
            if (cost === "") { showError(where + "saisissez le coût (0 si la marchandise est offerte)."); l.costInput.focus(); return null; }
            payloadLines.push({
                product_id: Number(l.productSelect.value),
                unit_id: Number(l.unitSelect.value),
                quantity: qty,
                unit_cost: cost
            });
        }
        return {
            supplier_id: Number(supplierSelect.value),
            supplier_reference: document.getElementById("supplier-reference").value.trim(),
            note: document.getElementById("note").value.trim(),
            lines: payloadLines
        };
    }

    function setBusy(busy, retryLabel) {
        sending = busy;
        submitButton.disabled = busy;
        submitButton.textContent = busy ? "Enregistrement…" : (retryLabel || "Enregistrer la réception");
    }

    function handleResult(result) {
        if (result.ok) {
            window.location.href = DETAIL_URL.replace("/0/", "/" + result.data.id + "/") + "?nouvelle=1";
            return;
        }
        // Résultat inconnu (coupure, panne serveur) : on garde la même clé pour rejouer sans doublon.
        if (result.networkError || result.status >= 500) {
            setBusy(false, "Réessayer l'envoi");
            showError(
                "La réponse du serveur n'est pas arrivée. La réception n'est peut-être pas enregistrée.",
                ["Vérifiez d'abord la liste des réceptions. Sinon, cliquez sur « Réessayer l'envoi » : même si elle était déjà enregistrée, elle ne le sera qu'une seule fois."]
            );
            return;
        }
        var body = result.data || {};
        if (body.code === "IDEMPOTENCY_KEY_REUSED") {
            setBusy(false, "Enregistrer la réception");
            showError(
                "Vous avez modifié la réception après un envoi dont le résultat est inconnu.",
                ["Vérifiez d'abord la liste des réceptions. Si elle n'y figure pas, cliquez sur « Nouvelle saisie » puis renvoyez."]
            );
            newEntryButton.hidden = false;
            return;
        }
        // Refus définitif (donnée invalide, règle métier) : rien n'a été écrit, nouvelle clé.
        idempotencyKey = AppApi.newKey();
        setBusy(false);
        showError(body.message || "La réception a été refusée.", body.details);
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (sending) { return; }
        clearError();
        var payload = buildPayload();
        if (!payload) { return; }
        setBusy(true);
        AppApi.postJson(API_URL, payload, idempotencyKey).then(handleResult);
    });

    newEntryButton.addEventListener("click", function () {
        idempotencyKey = AppApi.newKey();
        newEntryButton.hidden = true;
        clearError();
        setBusy(false);
    });

    addButton.addEventListener("click", addLine);

    // --- Démarrage ---------------------------------------------------------------

    supplierSelect.appendChild(option("", "Choisir le fournisseur…"));
    data.suppliers.forEach(function (s) { supplierSelect.appendChild(option(s.id, s.name)); });
    if (data.suppliers.length === 1) { supplierSelect.value = String(data.suppliers[0].id); }
    addLine();
    if (supplierSelect.value) { lines[0].productSelect.focus(); } else { supplierSelect.focus(); }
})();
